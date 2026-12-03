# -*- coding: utf-8 -*-
"""
数据管道：全市场行情采集 + Parquet 本地存储 + 增量更新。
每日自动拉取全市场快照，存储为 Parquet 列式格式，供选股/回测快速读取。
"""

import os
import sys
import json
import time
import math
import threading
import urllib.request
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(SCRIPT_DIR)
ROOT = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
PARQUET_DIR = os.path.join(ROOT, "data", "parquet")

try:
    import polars as pl
    HAS_POLARS = True
except ImportError:
    HAS_POLARS = False

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
    HAS_PARQUET = True
except ImportError:
    HAS_PARQUET = False


class DataPipeline:
    """
    数据管道：
    - 每日盘后拉取全市场快照 → 存为 daily_YYYYMMDD.parquet
    - 增量更新：只下载新交易日的数据
    - 提供 get_snapshot(date) / get_range(start, end) 查询接口
    """

    def __init__(self, config: dict):
        self.cfg = config
        self.timeout = config.get("data_source", {}).get("request_timeout", 15)
        self._headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Referer": "https://data.eastmoney.com/",
        }
        self._market_codes = None
        self._kline_cache = {}  # code -> (timestamp, kline) 简单会话内缓存
        self._kline_cache_ttl = config.get("data_source", {}).get("kline_cache_ttl", 600)
        os.makedirs(PARQUET_DIR, exist_ok=True)

    # ---------- 全市场代码 ----------
    def fetch_all_codes(self, force: bool = False) -> list[dict]:
        """从东方财富获取全市场A股代码列表(含价格/涨跌幅/换手/量比/流通市值等, 单请求)。带 60s TTL 缓存。"""
        now = time.time()
        if self._market_codes and not force:
            ts, data = self._market_codes
            if now - ts < 60:
                return data
        try:
            url = (
                "https://push2.eastmoney.com/api/qt/clist/get?"
                "pn=1&pz=6000&po=1&np=1&fltt=2&invt=2"
                "&fid=f12&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
                "&fields=f2,f3,f4,f5,f6,f7,f8,f9,f10,f12,f14,f15,f16,f17,f18,f20,f21,f115"
            )
            req = urllib.request.Request(url, headers=self._headers)
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            items = data.get("data", {}).get("diff", []) or []
            codes = []
            for it in items:
                codes.append({
                    "code": it.get("f12", ""),
                    "name": it.get("f14", ""),
                    "price": it.get("f2", 0) or 0,
                    "pct": it.get("f3", 0) or 0,
                    "change": it.get("f4", 0) or 0,
                    "open": it.get("f17", 0) or 0,
                    "high": it.get("f15", 0) or 0,
                    "low": it.get("f16", 0) or 0,
                    "prev_close": it.get("f18", 0) or 0,
                    "amplitude": it.get("f7", 0) or 0,
                    "turnover": it.get("f8", 0) or 0,
                    "volume_ratio": it.get("f10", 0) or 0,
                    "float_mv": (it.get("f21", 0) or 0) / 1e8,
                    "total_mv": (it.get("f20", 0) or 0) / 1e8,
                    "amount": it.get("f6", 0) or 0,
                    "pe_ttm": it.get("f115", 0) or 0,
                    "limit_up": it.get("f5", 0) or 0,
                    "limit_down": 0,  # EM doesn't directly provide this
                })
            self._market_codes = (now, codes)
            return codes
        except Exception as e:
            print(f"[DataPipeline] 全市场代码获取失败: {e}")
            return []

    def fetch_indices(self) -> dict:
        """获取主要指数实时行情（13个指数）。"""
        codes = ",".join([
            "sh000001",  # 上证指数
            "sz399001",  # 深证成指
            "sz399006",  # 创业板指
            "sh000688",  # 科创50
            "sh000016",  # 上证50
            "sh000300",  # 沪深300
            "sh000905",  # 中证500
            "sh000852",  # 中证1000
            "sz399005",  # 中小100
            "sz399106",  # 深证综指
            "sz399303",  # 国证2000
            "sz399673",  # 创业板50
            "sh000689",  # 科创创业50
        ])
        try:
            url = f"https://qt.gtimg.cn/q={codes}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                text = resp.read().decode("gbk", errors="replace")
            indices = {}
            for line in text.strip().split("\n"):
                if not line.strip():
                    continue
                parts = line.split("~")
                if len(parts) < 50:
                    continue
                code = parts[2]
                name = parts[1]
                price = float(parts[3]) if parts[3] else 0
                pct = float(parts[32]) if parts[32] else 0
                change = float(parts[31]) if parts[31] else 0
                # 额外字段：成交量(手)、成交额(万)、振幅、最高、最低、今开、昨收
                vol = float(parts[6]) if len(parts) > 6 and parts[6] else 0
                amount = float(parts[37]) if len(parts) > 37 and parts[37] else 0
                amplitude = float(parts[43]) if len(parts) > 43 and parts[43] else 0
                high = float(parts[33]) if len(parts) > 33 and parts[33] else 0
                low = float(parts[34]) if len(parts) > 34 and parts[34] else 0
                open_price = float(parts[5]) if len(parts) > 5 and parts[5] else 0
                prev_close = float(parts[4]) if len(parts) > 4 and parts[4] else 0
                indices[code] = {
                    "code": code, "name": name, "price": price,
                    "pct": pct, "change": change,
                    "volume": vol, "amount": amount, "amplitude": amplitude,
                    "high": high, "low": low, "open": open_price, "prev_close": prev_close,
                }
            return indices
        except Exception as e:
            print(f"[DataPipeline] 指数获取失败: {e}")
            return {}

    def fetch_index_kline(self, code: str, days: int = 60) -> list[dict]:
        """获取指数日K线数据。"""
        try:
            clean = code.replace("sh", "").replace("sz", "")
            prefix = "sh" if code.startswith("sh") else "sz"
            url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
                   f"param={prefix}{clean},day,,,{days},qfq")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://gu.qq.com/",
            })
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            klines = data.get("data", {}).get(f"{prefix}{clean}", {}).get("day", []) or \
                     data.get("data", {}).get(f"{prefix}{clean}", {}).get("qfqday", [])
            result = []
            for item in klines:
                if len(item) < 6:
                    continue
                result.append({
                    "date": str(item[0]),
                    "open": float(item[1]),
                    "close": float(item[2]),
                    "high": float(item[3]),
                    "low": float(item[4]),
                    "volume": float(item[5]) if len(item) > 5 else 0,
                })
            return result
        except Exception as e:
            print(f"[DataPipeline] 指数K线获取失败 {code}: {e}")
            return []

    def fetch_index_fund_flow(self, code: str) -> dict:
        """获取指数对应市场的资金流向数据。"""
        try:
            # 根据指数代码确定东方财富 secid
            market_map = {
                "sh000001": "1.000001",  # 上证→沪市
                "sh000016": "1.000016",  # 上证50
                "sh000300": "1.000300",  # 沪深300
                "sh000905": "1.000905",  # 中证500
                "sh000852": "1.000852",  # 中证1000
                "sh000688": "1.000688",  # 科创50
                "sh000689": "1.000689",  # 科创创业50
                "sz399001": "0.399001",  # 深证成指→深市
                "sz399006": "0.399006",  # 创业板指
                "sz399005": "0.399005",  # 中小100
                "sz399106": "0.399106",  # 深证综指
                "sz399303": "0.399303",  # 国证2000
                "sz399673": "0.399673",  # 创业板50
            }
            secid = market_map.get(code)
            if not secid:
                # 默认尝试：根据前缀 + 纯数字
                clean = code.replace("sh", "").replace("sz", "")
                mkt = "1" if code.startswith("sh") else "0"
                secid = f"{mkt}.{clean}"

            # 东方财富资金流K线
            url = (f"https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?"
                   f"secid={secid}&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57&lmt=5")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://data.eastmoney.com/",
            })
            with urllib.request.urlopen(req, timeout=5) as resp:
                d = json.loads(resp.read().decode("utf-8"))
            klines = d.get("data", {}).get("klines", []) or []
            if not klines:
                return {"main_net": 0, "super_large_net": 0, "large_net": 0, "medium_net": 0, "small_net": 0}
            # 取最新一条
            latest = klines[-1].split(",")
            # f51=日期, f52=主力净流入, f53=小单净流入, f54=中单净流入, f55=大单净流入, f56=超大单净流入, f57=日期
            return {
                "main_net": float(latest[1]) if len(latest) > 1 else 0,
                "small_net": float(latest[2]) if len(latest) > 2 else 0,
                "medium_net": float(latest[3]) if len(latest) > 3 else 0,
                "large_net": float(latest[4]) if len(latest) > 4 else 0,
                "super_large_net": float(latest[5]) if len(latest) > 5 else 0,
            }
        except Exception as e:
            print(f"[DataPipeline] 资金流获取失败 {code}: {e}")
            return {"main_net": 0, "super_large_net": 0, "large_net": 0, "medium_net": 0, "small_net": 0}

    # ---------- 实时行情（批量） ----------
    def fetch_realtime_batch(self, codes: list[str]) -> dict:
        """腾讯接口批量获取实时行情（50只/批）。自动补全 sh/sz 前缀。"""
        result = {}
        batch_size = 50
        for i in range(0, len(codes), batch_size):
            batch = codes[i:i + batch_size]
            try:
                # 确保代码有正确前缀
                formatted = []
                for c in batch:
                    clean = c.replace("sh", "").replace("sz", "")
                    prefix = "sh" if clean.startswith(("6", "9")) else "sz"
                    formatted.append(prefix + clean)
                qs = ",".join(formatted)
                url = f"https://qt.gtimg.cn/q={qs}"
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    text = resp.read().decode("gbk", errors="replace")
                for line in text.strip().split("\n"):
                    parts = line.split("~")
                    if len(parts) < 50:
                        continue
                    raw_code = parts[2]  # e.g. "300122" (no prefix)
                    # 尝试匹配原始输入代码
                    matched_code = None
                    for orig in batch:
                        if orig.replace("sh", "").replace("sz", "") == raw_code:
                            matched_code = orig
                            break
                    if not matched_code:
                        matched_code = raw_code
                    result[matched_code] = {
                        "code": code, "name": parts[1], "price": float(parts[3]) if parts[3] else 0,
                        "pct": float(parts[32]) if parts[32] else 0,
                        "change": float(parts[31]) if parts[31] else 0,
                        "open": float(parts[5]) if parts[5] else 0,
                        "high": float(parts[33]) if parts[33] else 0,
                        "low": float(parts[34]) if parts[34] else 0,
                        "prev_close": float(parts[4]) if parts[4] else 0,
                        "amplitude": float(parts[43]) if parts[43] else 0,
                        "turnover": float(parts[38]) if parts[38] else 0,
                        "volume_ratio": float(parts[49]) if parts[49] else 0,
                        "float_mv": float(parts[44]) if parts[44] else 0,
                        "amount": float(parts[37]) if parts[37] else 0,
                        "pe_ttm": float(parts[39]) if parts[39] else 0,
                        "limit_up": float(parts[47]) if parts[47] else 0,
                        "limit_down": float(parts[48]) if parts[48] else 0,
                    }
            except Exception as e:
                continue
        return result

    # ---------- K线 ----------
    def fetch_daily_kline(self, code: str, count: int = 120) -> list[dict]:
        """获取日K线（前复权），多源回退：新浪→东方财富→腾讯。带会话内缓存。"""
        clean = code.replace("sh", "").replace("sz", "")
        market = "sh" if clean.startswith(("6", "9")) else "sz"

        # 会话内缓存（同一 code 不重复拉网络）
        now = time.time()
        cached = self._kline_cache.get(code)
        if cached and now - cached[0] < self._kline_cache_ttl:
            return cached[1][-count:] if count else cached[1]

        # 本地优先：从 DuckDB 本地行情库读取（零网络调用，baostock ETL 落地）
        try:
            from backend.services.market_store import MarketStore
            local = MarketStore().get_daily(code, max(count, 120))
            if local and len(local) >= 20:
                self._kline_cache[code] = (now, local)
                return local[-count:] if count else local
        except Exception:
            pass

        # 源1：新浪 quotes.sina.cn K线（money.finance.sina.com.cn 被本机 IP 封禁时的主要可用源）
        result = self._try_sina_cn_kline(code, count)
        if result:
            self._kline_cache[code] = (now, result)
            return result

        # 源2：新浪原 K线（IP 解封后自动恢复）
        result = self._try_sina_kline(code, count)
        if result:
            self._kline_cache[code] = (now, result)
            return result

        # 源3：东方财富 K线
        result = self._try_eastmoney_kline(code, count)
        if result:
            self._kline_cache[code] = (now, result)
            return result

        # 源4：腾讯 K线
        result = self._try_tencent_kline(market, clean, count)
        if result:
            self._kline_cache[code] = (now, result)
            return result

        return []

    def _try_tencent_kline(self, market: str, clean: str, count: int) -> list[dict]:
        try:
            url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
                   f"param={market}{clean},day,,,{count},qfq")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            klines = data.get("data", {}).get(f"{market}{clean}", {}).get("qfqday", []) or \
                     data.get("data", {}).get(f"{market}{clean}", {}).get("day", [])
            if not klines:
                return []
            result = []
            for k in klines[-count:]:
                result.append({
                    "date": k[0], "open": float(k[1]), "close": float(k[2]),
                    "high": float(k[3]), "low": float(k[4]),
                    "volume": int(float(k[5])), "pct": round(float(k[6]), 2) if len(k) > 6 else 0,
                })
            return result
        except Exception:
            return []

    def _try_eastmoney_kline(self, code: str, count: int) -> list[dict]:
        try:
            clean = code.replace("sh", "").replace("sz", "")
            mkt = "1" if code.startswith("sh") else "0"
            url = (f"https://push2his.eastmoney.com/api/qt/stock/kline/get?"
                   f"secid={mkt}.{clean}&fields1=f1,f2,f3,f4,f5,f6"
                   f"&fields2=f51,f52,f53,f54,f55,f56,f57"
                   f"&klt=101&fqt=1&end=20500101&lmt={count}")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://quote.eastmoney.com/",
            })
            with urllib.request.urlopen(req, timeout=8) as resp:
                d = json.loads(resp.read().decode("utf-8"))
            klines = d.get("data", {}).get("klines", [])
            if not klines:
                return []
            result = []
            for k in klines:
                parts = k.split(",")
                if len(parts) >= 6:
                    result.append({
                        "date": parts[0],
                        "open": float(parts[1]),
                        "close": float(parts[2]),
                        "high": float(parts[3]),
                        "low": float(parts[4]),
                        "volume": int(float(parts[5])),
                        "pct": round(float(parts[8]), 2) if len(parts) > 8 else 0,
                    })
            return result
        except Exception:
            return []

    def _try_sina_cn_kline(self, code: str, count: int) -> list[dict]:
        """新浪 quotes.sina.cn K线接口（与 money.finance.sina.com.cn 不同子域，当前未被封）。
        返回 list[{date,open,close,high,low,volume,pct}]，pct 置 0（由策略自行计算）。"""
        try:
            url = (f"https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
                   f"?symbol={code}&scale=240&datalen={count}")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://finance.sina.com.cn",
            })
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not isinstance(data, list) or not data:
                return []
            result = []
            for d in data[-count:]:
                try:
                    result.append({
                        "date": str(d.get("day", "")),
                        "open": float(d.get("open", 0)),
                        "close": float(d.get("close", 0)),
                        "high": float(d.get("high", 0)),
                        "low": float(d.get("low", 0)),
                        "volume": int(float(d.get("volume", 0))),
                        "pct": 0,
                    })
                except Exception:
                    continue
            return result
        except Exception:
            return []

    def _try_sina_kline(self, code: str, count: int) -> list[dict]:
        try:
            url = (f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                   f"CN_MarketData.getKLineData?symbol={code}&scale=240&ma=no&datalen={count}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not data:
                return []
            result = []
            for d in data[-count:]:
                result.append({
                    "date": str(d.get("day", "")),
                    "open": float(d.get("open", 0)),
                    "close": float(d.get("close", 0)),
                    "high": float(d.get("high", 0)),
                    "low": float(d.get("low", 0)),
                    "volume": int(float(d.get("volume", 0))),
                    "pct": 0,
                })
            return result
        except Exception:
            return []

    def is_trading_now(self) -> bool:
        """判断当前是否处于 A 股交易时段（周一至周五 9:30-11:30 / 13:00-15:00）。"""
        now = datetime.now()
        if now.weekday() >= 5:
            return False
        t = now.hour * 60 + now.minute
        return (9 * 60 + 30 <= t <= 11 * 60 + 30) or (13 * 60 <= t <= 15 * 60)

    def is_lunch_now(self) -> bool:
        """判断当前是否处于午间休市（周一至周五 11:30-13:00）。"""
        now = datetime.now()
        if now.weekday() >= 5:
            return False
        t = now.hour * 60 + now.minute
        return 11 * 60 + 30 < t < 13 * 60

    def _try_sina_full_day(self, code: str) -> list[dict]:
        """新浪 quotes.sina.cn 1分钟K线：取最近一个完整交易日（>=200根）的全天分时。

        用于非交易时段展示「一整天的效果」。返回字段含真实成交额 amount（元，每分钟）。
        """
        try:
            url = (f"https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
                   f"?symbol={code}&scale=1&datalen=480")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not data or not isinstance(data, list):
                return []
            by_day: dict = {}
            for d in data:
                day = (d.get("day") or "")[:10]
                if day:
                    by_day.setdefault(day, []).append(d)
            chosen = None
            for day in sorted(by_day.keys(), reverse=True):
                if len(by_day[day]) >= 200:
                    chosen = day
                    break
            if not chosen:
                chosen = sorted(by_day.keys())[-1] if by_day else None
            if not chosen:
                return []
            result = []
            for d in by_day[chosen]:
                day = d.get("day", "")
                t = day.replace("-", "").replace(":", "").replace(" ", "")
                result.append({
                    "t": t,
                    "o": float(d.get("open", 0)),
                    "c": float(d.get("close", 0)),
                    "h": float(d.get("high", 0)),
                    "l": float(d.get("low", 0)),
                    "v": int(round(float(d.get("volume", 0)) / 100)),  # 股→手
                    "amt": float(d.get("amount", 0)),  # 元（每分钟）
                })
            return result
        except Exception:
            return []

    def fetch_intraday(self, code: str, mode: str = 'auto') -> list[dict]:
        """获取1分钟分时数据，多源回退。

        源顺序按本环境实测可用性排列：
          1) 腾讯分时  web.ifzq.gtimg.cn（交易日实时，网络当前可用）
          2) 新浪 quotes.sina.cn 1分钟K线 scale=1（最稳定备用源）
          3) 东方财富分时 push2（本环境常被封，兜底）
          4) 新浪 money.finance 分时（本环境 IP 被封，兜底）
        注意：把可用源放前面，避免后面被封源各自 8s 超时吃掉 10s 总上限。
        """
        if mode == 'full':
            return self._try_sina_full_day(code)
        if mode == 'today':
            return self._try_tencent_minute(code)

        # auto（默认）——按当前时间状态智能选择分时数据
        if self.is_trading_now():
            # 交易时段（上午/下午盘中）：腾讯实时当日，逐步更新
            result = self._try_tencent_minute(code)
            if result:
                return result
        elif self.is_lunch_now():
            # 午间休市：仍显示「今日上午」分时（不刷新），优先腾讯当日、兜底新浪当日
            result = self._try_tencent_minute(code)
            if result:
                return result
        else:
            # 非交易时段：盘前 / 收盘后 / 非交易日
            #   - 当日已收盘 → _try_sina_full_day 取「今日全天」
            #   - 盘前或非交易日 → 取「上一交易日全天」
            full = self._try_sina_full_day(code)
            if full:
                return full

        # 源2：新浪 quotes.sina.cn 1分钟K线（当前环境最稳定）
        result = self._try_sina_kline_minute(code)
        if result:
            return result

        # 源3：东方财富分时（兜底）
        result = self._try_eastmoney_minute(code)
        if result:
            return result

        # 源4：新浪分时（兜底）
        result = self._try_sina_minute(code)
        if result:
            return result

        return []

    def _try_tencent_minute(self, code: str) -> list[dict]:
        """腾讯分时：web.ifzq.gtimg.cn，返回当日逐分钟数据。本环境网络当前可用。

        注意：腾讯返回的 量/额 为「累计值」（单调递增），需差分还原为每分钟值；
        同时补真实成交额 amt（元），v 统一为「手」。
        """
        try:
            clean = code.replace("sh", "").replace("sz", "")
            market = "sh" if clean.startswith(("6", "9")) else "sz"
            url = (f"https://web.ifzq.gtimg.cn/appstock/app/minute/query?"
                   f"_var=min_data&code={market}{clean}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                text = resp.read().decode("utf-8")
            # 响应形如 min_data={...}，去掉前缀再解析
            if text.startswith("min_data="):
                text = text[len("min_data="):]
            data = json.loads(text)
            node = data.get("data", {}).get(f"{market}{clean}", {}).get("data", {})
            lines = node.get("data", [])
            if not isinstance(lines, list):
                return []
            result = []
            prev_v = 0.0
            prev_a = 0.0
            for r in lines:
                if isinstance(r, str):
                    parts = r.split()
                    if len(parts) < 4:
                        continue
                    t = parts[0]
                    price = float(parts[1])
                    cur_v = float(parts[2])
                    cur_a = float(parts[3])
                elif isinstance(r, list) and len(r) >= 4:
                    t = str(r[0])
                    price = float(r[1])
                    cur_v = float(r[2])
                    cur_a = float(r[3])
                else:
                    continue
                mv = max(cur_v - prev_v, 0.0)   # 每分钟成交量（手）
                ma_ = max(cur_a - prev_a, 0.0)  # 每分钟成交额（元）
                prev_v, prev_a = cur_v, cur_a
                result.append({
                    "t": t,
                    "o": price, "h": price, "l": price, "c": price,
                    "v": int(mv),
                    "amt": ma_,
                })
            return result[-250:]
        except Exception:
            return []

    def _try_sina_kline_minute(self, code: str) -> list[dict]:
        """新浪 quotes.sina.cn 1分钟K线（scale=1），本环境稳定可用，作为分时备用源/盘中兜底。

        返回最近 datalen 个 1 分钟 bar（交易时段含当日），字段含 open/high/low/close、
        真实成交额 amount（元，每分钟）；volume 为股，统一除 100 转「手」。
        day 形如 "2026-08-07 09:54:00"，归一化为 "202608070954"（前端按尾4位取 HHMM）。
        """
        try:
            url = (f"https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
                   f"?symbol={code}&scale=1&datalen=242")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not data or not isinstance(data, list):
                return []
            result = []
            for d in data:
                day = d.get("day", "")
                t = day.replace("-", "").replace(":", "").replace(" ", "")
                result.append({
                    "t": t,
                    "o": float(d.get("open", 0)),
                    "c": float(d.get("close", 0)),
                    "h": float(d.get("high", 0)),
                    "l": float(d.get("low", 0)),
                    "v": int(round(float(d.get("volume", 0)) / 100)),  # 股→手
                    "amt": float(d.get("amount", 0)),  # 元（每分钟）
                })
            return result[-250:]
        except Exception:
            return []

    def _try_eastmoney_minute(self, code: str) -> list[dict]:
        try:
            clean = code.replace("sh", "").replace("sz", "")
            mkt = "1" if code.startswith("sh") else "0"
            url = (f"https://push2.eastmoney.com/api/qt/stock/trends2/get?"
                   f"secid={mkt}.{clean}&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13"
                   f"&fields2=f51,f52,f53,f54,f55,f56,f57,f58"
                   f"&ndays=1&iscr=0")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://quote.eastmoney.com/",
            })
            with urllib.request.urlopen(req, timeout=8) as resp:
                d = json.loads(resp.read().decode("utf-8"))
            trends = d.get("data", {}).get("trends", [])
            if not trends:
                return []
            result = []
            for t in trends:
                parts = t.split(",")
                if len(parts) >= 8:
                    result.append({
                        "t": parts[0],
                        "o": float(parts[1]),
                        "c": float(parts[2]),
                        "h": float(parts[3]),
                        "l": float(parts[4]),
                        "v": int(float(parts[5])),
                    })
            return result[-250:]
        except Exception:
            return []

    def _try_sina_minute(self, code: str) -> list[dict]:
        try:
            url = (f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                   f"CN_MarketData.getMinuteData?symbol={code}&datalen=1")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not data or not isinstance(data, list):
                return []
            result = []
            for d in data:
                result.append({
                    "t": str(d.get("date", "")),
                    "o": float(d.get("open", 0)),
                    "c": float(d.get("avg_price", d.get("price", 0))),
                    "h": float(d.get("high", 0)),
                    "l": float(d.get("low", 0)),
                    "v": int(float(d.get("volume", 0))),
                })
            return result[-250:]
        except Exception:
            return []

    # ---------- Parquet 存储 ----------
    def save_daily_snapshot(self, date_str: str = None):
        """下载当日全市场快照并保存为 Parquet。"""
        if not HAS_POLARS or not HAS_PARQUET:
            print("[DataPipeline] polars/pyarrow 未安装，跳过 Parquet 存储")
            return False
        date_str = date_str or datetime.now().strftime("%Y%m%d")
        filepath = os.path.join(PARQUET_DIR, f"daily_{date_str}.parquet")
        if os.path.exists(filepath):
            print(f"[DataPipeline] {date_str} 快照已存在，跳过")
            return True
        codes = self.fetch_all_codes()
        if not codes:
            print("[DataPipeline] 无市场数据，跳过")
            return False
        try:
            df = pl.DataFrame(codes)
            df = df.with_columns(pl.lit(date_str).alias("snapshot_date"))
            df.write_parquet(filepath)
            print(f"[DataPipeline] 保存快照: {filepath} ({len(codes)} 只)")
            return True
        except Exception as e:
            print(f"[DataPipeline] Parquet 写入失败: {e}")
            return False

    def get_snapshot(self, date_str: str = None) -> pl.DataFrame:
        """读取指定日期的全市场快照。"""
        if not HAS_POLARS:
            return pl.DataFrame()
        if date_str is None:
            # 找最近的一个快照
            files = sorted(Path(PARQUET_DIR).glob("daily_*.parquet"), reverse=True)
            if files:
                filepath = str(files[0])
            else:
                return pl.DataFrame()
        else:
            filepath = os.path.join(PARQUET_DIR, f"daily_{date_str}.parquet")
            if not os.path.exists(filepath):
                return pl.DataFrame()
        try:
            return pl.read_parquet(filepath)
        except Exception:
            return pl.DataFrame()

    def get_snapshot_range(self, start_date: str, end_date: str) -> pl.DataFrame:
        """读取一段日期范围内的快照。"""
        if not HAS_POLARS:
            return pl.DataFrame()
        dfs = []
        files = sorted(Path(PARQUET_DIR).glob("daily_*.parquet"))
        for f in files:
            date_str = f.stem.replace("daily_", "")
            if start_date <= date_str <= end_date:
                try:
                    dfs.append(pl.read_parquet(str(f)))
                except Exception:
                    continue
        if dfs:
            return pl.concat(dfs)
        return pl.DataFrame()

    def list_available_dates(self) -> list[str]:
        """列出所有已存储的快照日期。"""
        files = sorted(Path(PARQUET_DIR).glob("daily_*.parquet"), reverse=True)
        return [f.stem.replace("daily_", "") for f in files]

    # ---------- 全市场扫描（Polars 加速） ----------
    def scan_full_market(self, date_str: str = None) -> list[dict]:
        """使用 Polars 对全市场快照做快速筛选。"""
        if HAS_POLARS:
            df = self.get_snapshot(date_str)
            if df.height > 0:
                # 基础过滤
                scfg = self.cfg.get("screen", {})
                filtered = df.filter(
                    (pl.col("pct") >= scfg.get("min_pct", 0.5)) &
                    (pl.col("pct") <= scfg.get("max_pct", 7.0)) &
                    (pl.col("amplitude") >= scfg.get("min_amplitude", 2.0)) &
                    (pl.col("turnover") >= scfg.get("min_turnover", 1.5)) &
                    (pl.col("volume_ratio") >= scfg.get("min_volume_ratio", 1.0))
                )
                return filtered.to_dicts()
        # Fallback: 网络实时拉取
        codes = self.fetch_all_codes()
        return [c for c in codes if self._quick_filter(c)]

    def _quick_filter(self, q: dict) -> bool:
        scfg = self.cfg.get("screen", {})
        pct = q.get("pct", 0)
        if not (scfg.get("min_pct", 0.5) <= pct <= scfg.get("max_pct", 7.0)):
            return False
        amp = q.get("amplitude", 0)
        if not (scfg.get("min_amplitude", 2.0) <= amp <= scfg.get("max_amplitude", 9.0)):
            return False
        to = q.get("turnover", 0)
        if not (scfg.get("min_turnover", 1.5) <= to <= scfg.get("max_turnover", 18.0)):
            return False
        vr = q.get("volume_ratio", 0)
        if vr < scfg.get("min_volume_ratio", 1.0):
            return False
        return True

    def get_stock_kline_history(self, code: str, start_date: str, end_date: str) -> list[dict]:
        """获取股票的历史K线（用于回测）。优先从 Parquet 读取，否则网络拉取。"""
        if HAS_POLARS:
            df = self.get_snapshot_range(start_date.replace("-", ""), end_date.replace("-", ""))
            if df.height > 0:
                stock_df = df.filter(pl.col("code") == code)
                if stock_df.height > 0:
                    return stock_df.to_dicts()
        return self.fetch_daily_kline(code, 365)
