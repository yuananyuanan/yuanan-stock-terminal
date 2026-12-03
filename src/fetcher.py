# -*- coding: utf-8 -*-
"""
数据获取模块：对接腾讯公开行情接口（无需鉴权）。
- 实时报价 qt.gtimg.cn
- 日K线  web.ifzq.gtimg.cn/fqkline
- 分时(1分钟) web.ifzq.gtimg.cn/mkline
- 全市场代码 东方财富 clist（可选，失败回退 watchlist）
含内存缓存与错误处理；任一接口失败均不致命，降级处理。
"""

import json
import time
import urllib.request
import urllib.parse
import os
from datetime import datetime, timedelta
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import config as cfg_mod
except Exception:
    import sys, os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config as cfg_mod


class Fetcher:
    def __init__(self, cfg):
        self.cfg = cfg
        self.ds = cfg["data_source"]
        self.timeout = self.ds.get("request_timeout", 12)
        self.cache_seconds = self.ds.get("cache_seconds", 3)
        self.kline_cache_days = self.ds.get("kline_cache_days", 1)
        self._cache = {}          # key -> (expire_ts, value)
        self._headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        self._em_headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://data.eastmoney.com/",
            "X-Requested-With": "XMLHttpRequest",
        }
        self._universe_cache = (0, None)

    # ----------------------- 基础请求 -----------------------
    def _get(self, url, decode="utf-8", headers=None):
        h = headers or self._headers
        req = urllib.request.Request(url, headers=h)
        # 绕过系统代理（沙箱环境代理可能阻断外部请求）
        try:
            proxy_handler = urllib.request.ProxyHandler({})
            opener = urllib.request.build_opener(proxy_handler)
            with opener.open(req, timeout=self.timeout) as r:
                return r.read().decode(decode, errors="replace")
        except Exception:
            # 回退到默认（走代理）
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read().decode(decode, errors="replace")

    def _cached(self, key, ttl, fn):
        now = time.time()
        if key in self._cache:
            ts, val = self._cache[key]
            if ts > now:
                return val
        val = fn()
        self._cache[key] = (now + ttl, val)
        return val

    # ----------------------- 实时报价 -----------------------
    def get_realtime(self, codes):
        """批量获取实时报价。codes: list[str]。返回 {code: quote_dict}。"""
        if not codes:
            return {}
        api = self.ds["realtime_api"]
        out = {}
        # 每批最多 80 个，避免超长 URL
        for i in range(0, len(codes), 80):
            batch = codes[i:i + 80]
            url = api + ",".join(batch)
            try:
                raw = self._cached("rt:" + ",".join(batch), self.cache_seconds,
                                   lambda: self._get(url, "gbk"))
            except Exception as e:
                print("[fetcher] realtime batch failed:", e)
                continue
            for line in raw.strip().split(";"):
                line = line.strip()
                if not line.startswith("v_"):
                    continue
                try:
                    eq = line.index("=")
                    code = line[2:eq]
                    s = line[eq + 2:line.rindex('"')]
                    q = self._parse_quote(code, s)
                    if q:
                        out[code] = q
                except Exception:
                    continue
        return out

    @staticmethod
    def _parse_quote(code, s):
        p = s.split("~")
        if len(p) < 50:
            return None
        try:
            def f(i):
                try:
                    return float(p[i])
                except Exception:
                    return 0.0
            is_index = code.startswith(("sh000", "sz399"))
            q = {
                "code": code,
                "name": p[1],
                "price": f(3),
                "prev_close": f(4),
                "open": f(5),
                "change": f(31),
                "pct": f(32),
                "high": f(33),
                "low": f(34),
                "turnover": f(38) if not is_index else 0.0,
                "amplitude": f(43),
                "float_mv": f(44) if not is_index else 0.0,
                "total_mv": f(45) if not is_index else 0.0,
                "limit_up": f(47),
                "limit_down": f(48),
                "volume_ratio": f(49),
                "amount": f(37),           # 成交额(万)，指数与个股均可用
                "time": p[30],
            }
            return q
        except Exception:
            return None

    # ----------------------- 日K线 -----------------------
    def get_daily_kline(self, code, count=60):
        """返回 [{date,open,close,high,low,volume}] 升序。失败返回 []。"""
        key = "dk:%s:%d" % (code, count)
        ttl = self.kline_cache_days * 86400

        def fn():
            api = self.ds["kline_api"]
            url = api + "%s,day,,,%d,qfq" % (code, count)
            try:
                d = json.loads(self._get(url))
                node = d["data"][code]
                rows = node.get("qfqday") or node.get("day") or []
                out = []
                for r in rows:
                    out.append({
                        "date": r[0],
                        "open": float(r[1]), "close": float(r[2]),
                        "high": float(r[3]), "low": float(r[4]),
                        "volume": float(r[5]),
                    })
                return out
            except Exception as e:
                # 非致命：K线域名可能被网络环境屏蔽
                return []
        return self._cached(key, ttl, fn)

    # ----------------------- 分时(1分钟) -----------------------
    def get_intraday(self, code):
        """返回 [{t,o,c,h,l,v}] 当日1分钟线。
        当日无数据时（休市/周末），回退到最近交易日。
        """
        key = "id:%s" % code
        ttl = 60
        today = datetime.now().strftime("%Y%m%d")

        def fn():
            api = self.ds["intraday_api"]
            # 尝试今天、昨天、前天（跳过周末）
            dates = _recent_trading_dates(3)
            for day in dates:
                url = api + "%s,m1,%s,320" % (code, day)
                try:
                    d = json.loads(self._get(url))
                    node = d["data"][code]
                    keys = [k for k in node.keys() if k not in ("qt", "mx", "version", "prec")]
                    if not keys:
                        continue
                    bars = node[keys[0]]
                    if not bars:
                        continue
                    out = []
                    for b in bars:
                        out.append({
                            "t": str(b[0]),
                            "o": float(b[1]), "c": float(b[2]),
                            "h": float(b[3]), "l": float(b[4]),
                            "v": float(b[5]),
                        })
                    # 如果不是今天的数据，缩短缓存时间
                    if out:
                        return out
                except Exception:
                    continue
            # 兜底：腾讯分时域名被网络环境屏蔽时，用 westock 高精度 1 分钟 K 线
            try:
                from westock_bridge import fetch_m1_bars, _recent_trading_date
                bars = fetch_m1_bars(code, _recent_trading_date())
                if bars:
                    return bars
            except Exception:
                pass
            return []
        return self._cached(key, ttl, fn)

    # ----------------------- 全市场代码 -----------------------
    def get_stock_list(self):
        """返回候选代码列表（已按 universe 规则过滤）。失败回退 watchlist。"""
        now = time.time()
        ts, val = self._universe_cache
        if val is not None and ts > now:
            return val
        codes = self._fetch_full_market()
        if not codes:
            codes = list(self.cfg["universe"]["watchlist"])
        codes = self._filter_universe(codes)
        self._universe_cache = (now + 86400, codes)
        return codes

    def _fetch_full_market(self):
        if not self.cfg["universe"].get("use_full_market", True):
            return []
        api = self.ds["stocklist_api"]
        fs = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"  # 沪A/深A/创业板/科创等
        url = "%s?pn=1&pz=6000&fs=%s&fields=f12,f13,f14" % (api, urllib.parse.quote(fs))
        try:
            d = json.loads(self._get(url, headers=self._em_headers))
            diff = d.get("data", {}).get("diff", [])
            out = []
            for it in diff:
                c = it.get("f12")
                mkt = it.get("f13")  # 1=上交所 0=深交所
                name = it.get("f14", "")
                if not c:
                    continue
                prefix = "sh" if mkt == 1 else "sz"
                out.append((prefix + c, name))
            return out
        except Exception as e:
            print("[fetcher] full market list failed (回退 watchlist):", e)
            return []

    def _filter_universe(self, items):
        u = self.cfg["universe"]
        inc_cyb = u.get("include_cyb", True)
        inc_kcb = u.get("include_kcb", False)
        inc_bj = u.get("include_bj", False)
        ex_st = u.get("exclude_st", True)
        out = []
        for it in items:
            if isinstance(it, tuple):
                code, name = it
            else:
                code, name = it, ""
            num = code[2:]
            # 市场过滤
            if num.startswith("688") and not inc_kcb:       # 科创板
                continue
            if num.startswith("30") and not inc_cyb:         # 创业板
                continue
            if num.startswith(("8", "4", "92")) and not inc_bj:  # 北交所
                continue
            if num.startswith(("00", "60", "30", "68")) is False and not inc_bj:
                # 其他非常规前缀（如 9/5 指数、B股）排除
                if not (num.startswith(("00", "60", "30", "68"))):
                    continue
            if ex_st and ("ST" in name.upper() or "退" in name):
                continue
            out.append(code)
        return out

    # ----------------------- 大盘指数 -----------------------
    def get_indices(self):
        """返回主要指数实时行情。"""
        codes = [
            # 三大核心
            "sh000001",  # 上证指数
            "sz399001",  # 深证成指
            "sz399006",  # 创业板指
            # 上海
            "sh000688",  # 科创50
            "sh000016",  # 上证50
            "sh000300",  # 沪深300
            "sh000905",  # 中证500
            "sh000852",  # 中证1000
            # 深圳
            "sz399005",  # 中小100
            "sz399106",  # 深证综指
            "sz399303",  # 国证2000
            # 其他重点
            "sh000852",  # 中证1000
            "sz399673",  # 创业板50
            "sh000689",  # 科创创业50
        ]
        return self.get_realtime(codes)

    # ----------------------- 市场情绪（涨跌家数/涨停/跌停） -----------------------
    def get_market_sentiment(self):
        """从全市场报价中统计涨跌家数、涨停跌停数。依赖 get_stock_list 的结果。"""
        key = "sentiment"
        ttl = 30  # 30秒缓存

        def fn():
            codes = self.get_stock_list()
            if not codes or len(codes) < 10:
                return {"up": 0, "down": 0, "flat": 0, "limit_up": 0,
                        "limit_down": 0, "total": 0, "up_ratio": 0,
                        "avg_pct": 0, "strong": False}
            # 分批取报价（复用 get_realtime 的缓存）
            rt = self.get_realtime(codes)
            up = down = flat = limit_up = limit_down = 0
            total_pct = 0.0
            count = 0
            for code, q in rt.items():
                if code.startswith(("sh000", "sz399")):
                    continue  # 排除指数
                pct = q.get("pct", 0)
                price = q.get("price", 0)
                lu = q.get("limit_up", 0)
                ld = q.get("limit_down", 0)
                if pct > 0.01:
                    up += 1
                elif pct < -0.01:
                    down += 1
                else:
                    flat += 1
                if lu and price >= lu - 0.01:
                    limit_up += 1
                if ld and price <= ld + 0.01:
                    limit_down += 1
                total_pct += pct
                count += 1
            total = up + down + flat
            avg_pct = round(total_pct / count, 2) if count else 0
            up_ratio = round(up / total * 100, 1) if total else 0
            strong = up_ratio > 60 and avg_pct > 0.3
            return {
                "up": up, "down": down, "flat": flat,
                "limit_up": limit_up, "limit_down": limit_down,
                "total": total, "up_ratio": up_ratio,
                "avg_pct": avg_pct, "strong": strong,
            }
        return self._cached(key, ttl, fn)

    # ----------------------- 行业板块涨跌排名 -----------------------
    def get_sectors(self):
        """获取行业板块列表。优先 EastMoney，失败回退本地行业映射聚合。"""
        key = "sectors"
        ttl = 120

        # 如果缓存未过期且不为空，直接返回
        now = time.time()
        if key in self._cache and (now - self._cache[key][0]) < ttl:
            val = self._cache[key][1]
            if val:
                return val

        def fn():
            # --- 方案1: 东方财富 ---
            try:
                api = self.ds.get("sector_api", "https://push2.eastmoney.com/api/qt/clist/get")
                fs = "m:90+t:2"
                fields = "f2,f3,f4,f8,f12,f14,f104,f105,f128"
                url = "%s?pn=1&pz=50&po=1&np=1&fltt=2&invt=2&fid=f3&fs=%s&fields=%s" % (api, fs, fields)
                raw = self._get(url, headers=self._em_headers)
                d = json.loads(raw)
                diff = d.get("data", {}).get("diff", [])
                if diff:
                    out = []
                    for it in diff:
                        out.append({
                            "name": it.get("f14", ""),
                            "pct": round(it.get("f3", 0) or 0, 2),
                            "change": it.get("f4", 0) or 0,
                            "turnover": it.get("f8", 0) or 0,
                            "up_count": it.get("f104", 0) or 0,
                            "down_count": it.get("f105", 0) or 0,
                            "lead_stock": it.get("f128", ""),
                            "code": it.get("f12", ""),
                        })
                    out.sort(key=lambda x: x["pct"], reverse=True)
                    return out
            except Exception:
                pass

            # --- 方案2: 本地行业映射聚合（离线可用）---
            try:
                if not self._industry_bulk_loaded and not self._industry_bulk_failed:
                    self._load_industry_bulk()
                sector_stats = {}  # sector_name → {count, codes}
                for code, sec in self._INDUSTRY_MAP.items():
                    if sec not in sector_stats:
                        sector_stats[sec] = {"count": 0, "codes": []}
                    sector_stats[sec]["count"] += 1
                    sector_stats[sec]["codes"].append(code)

                out = []
                for name, stats in sorted(sector_stats.items(), key=lambda x: -x[1]["count"]):
                    if stats["count"] >= 3:  # 至少3只股票
                        out.append({
                            "name": name,
                            "pct": 0,
                            "change": 0,
                            "turnover": 0,
                            "up_count": 0,
                            "down_count": 0,
                            "lead_stock": stats["codes"][:5],
                            "code": stats["codes"][0] if stats["codes"] else "",
                            "stock_count": stats["count"],
                        })
                return out[:50]
            except Exception:
                return []
        return self._cached(key, ttl, fn)

    # ----------------------- 个股所属行业 -----------------------
    _INDUSTRY_MAP = {}
    _NAME_INDEX = {}  # code → stock_name 搜索索引用
    _industry_bulk_loaded = False
    _industry_bulk_failed = False  # Sina API 熔断标记

    def _load_industry_bulk(self):
        """批量加载全市场个股行业映射（通过新浪板块接口）。"""
        if self._industry_bulk_loaded or self._industry_bulk_failed:
            return
        try:
            # 新浪行业分类列表页
            url = "http://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php"
            sina_headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "http://finance.sina.com.cn/",
            }
            req = urllib.request.Request(url, headers=sina_headers)
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read().decode("gbk", errors="replace")
            json_str = raw.split("=", 1)[1].strip().rstrip(";")
            data = json.loads(json_str)
            # 逐板块获取成分股
            for k, v in data.items():
                p = v.split(",")
                if len(p) < 5:
                    continue
                sector_code = p[0]
                sector_name = p[1]
                # 获取板块内个股
                try:
                    stu_url = ("http://vip.stock.finance.sina.com.cn/quotes_service/api/"
                               "json_v2.php/Market_Center.getHQNodeData?page=1&num=100"
                               "&sort=changepercent&asc=0&node=%s&symbol=&_s_r_a=init" % sector_code)
                    stu_raw = self._get(stu_url, decode="utf-8")
                    stu_data = json.loads(stu_raw)
                    for it in stu_data:
                        code = it.get("code", "") or it.get("symbol", "")
                        if not code:
                            continue
                        # 统一转换为 sh/sz+6位 格式
                        if code.startswith(("sh", "sz", "bj")):
                            std_code = code
                        elif len(code) == 6:
                            # 纯6位数字：6开头=沪市，0/3开头=深市，8/4开头=北交所
                            prefix = "sh" if code[0] == "6" else ("bj" if code[0] in ("8", "4") else "sz")
                            std_code = prefix + code
                        else:
                            continue
                        self._INDUSTRY_MAP[std_code] = sector_name
                        name = it.get("name", "")
                        if name:
                            self._NAME_INDEX[std_code] = name
                except Exception:
                    continue
            self._industry_bulk_loaded = True
            sample = list(self._INDUSTRY_MAP.items())[:5]
            print("[fetcher] industry map loaded:", len(self._INDUSTRY_MAP), "stocks, samples:", sample)
        except Exception as e:
            print("[fetcher] industry bulk load failed:", e)
            self._industry_bulk_failed = True

    def get_industry_index(self, allow_network=True):
        """返回 {code: stock_name} 索引。
        priority: 内存缓存 → 本地文件 → Sina网络加载(可选)
        """
        if self._NAME_INDEX:
            return self._NAME_INDEX
        # 1. 本地文件（秒级加载）
        try:
            # 尝试多个可能路径
            for idx_path in [
                os.path.join(HERE, "..", "data", "stock_index.json"),
                "/Users/jianggangqiang/WorkBuddy/隔夜持股/data/stock_index.json",
            ]:
                if os.path.exists(idx_path):
                    with open(idx_path, "r", encoding="utf-8") as f:
                        self._NAME_INDEX = json.load(f)
                    print("[fetcher] stock index loaded:", len(self._NAME_INDEX), "stocks from", idx_path)
                    if self._NAME_INDEX:
                        return self._NAME_INDEX
        except Exception:
            pass
        # 2. Sina网络（后台异步加载，不阻塞）
        if allow_network and not self._industry_bulk_loaded and not self._industry_bulk_failed:
            try:
                self._load_industry_bulk()
            except Exception:
                pass
        return self._NAME_INDEX

    def get_stock_industry(self, code):
        """返回个股所属行业名称。优先用 MX 申万分类，其次 Sina 缓存。"""
        # 优先从 MX 行业桥接模块获取
        try:
            import mx_industry
            short = mx_industry.get_industry_short(code)
            if short:
                return short
            preferred = mx_industry.get_preferred_industry(code)
            if preferred:
                return preferred
        except ImportError:
            pass
        # 回退 Sina 批量加载
        if code in self._INDUSTRY_MAP:
            return self._INDUSTRY_MAP[code]
        if not self._industry_bulk_loaded and not self._industry_bulk_failed:
            self._load_industry_bulk()
        return self._INDUSTRY_MAP.get(code, "")

    # ----------------------- 板块内个股 -----------------------
    def get_sector_stocks(self, sector_code, max_count=20):
        """获取板块内个股列表（通过新浪接口）。
        sector_code: 板块代码（如 'new_ysjs'）
        """
        key = "sec_stk:%s" % sector_code
        ttl = 120

        def fn():
            try:
                url = ("http://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                       "Market_Center.getHQNodeData?page=1&num=%d&sort=changepercent&asc=0"
                       "&node=%s&symbol=&_s_r_a=init" % (max_count, sector_code))
                raw = self._get(url, decode="utf-8")
                data = json.loads(raw)
                out = []
                for it in data:
                    out.append({
                        "code": it.get("code", ""),
                        "name": it.get("name", ""),
                        "price": float(it.get("trade", 0) or 0),
                        "pct": float(it.get("changepercent", 0) or 0),
                        "change": float(it.get("pricechange", 0) or 0),
                        "turnover": float(it.get("turnoverratio", 0) or 0),
                        "amount": float(it.get("amount", 0) or 0),
                    })
                return out
            except Exception as e:
                print("[fetcher] sector_stocks failed:", e)
                return []
        return self._cached(key, ttl, fn)


def _recent_trading_dates(n=3):
    """返回最近 n 个可能交易日的日期列表（YYYYMMDD）。跳过周末。"""
    dates = []
    d = datetime.now()
    while len(dates) < n:
        ds = d.strftime("%Y%m%d")
        if d.weekday() < 5:  # 跳过周六(5)周日(6)
            dates.append(ds)
        d -= timedelta(days=1)
    return dates
