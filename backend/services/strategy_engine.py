# -*- coding: utf-8 -*-
"""
多策略选股引擎：可插拔策略架构。
- 每个策略是一个独立的 Strategy 类，实现 score(stock_data) → (score, reasons)
- 策略汇总后由 Portfolio Manager 裁决、去重、降级
- 支持自定义策略输入（JSON 条件表达式）
"""

from __future__ import annotations
import math
import os
import sys
from typing import Optional
from dataclasses import dataclass, field
from abc import ABC, abstractmethod
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

from .data_pipeline import DataPipeline


# ---------- 工具函数 ----------
def _bell(x: float, center: float, sigma: float) -> float:
    if sigma <= 0:
        return 1.0 if abs(x - center) < 1e-9 else 0.0
    return math.exp(-((x - center) / sigma) ** 2)

def _ma(values: list[float], n: int) -> Optional[float]:
    if len(values) < n:
        return None
    return sum(values[-n:]) / n

def _ema(values: list[float], n: int) -> Optional[list[float]]:
    if len(values) < 2:
        return None
    k = 2.0 / (n + 1)
    result = [values[0]]
    for v in values[1:]:
        result.append(v * k + result[-1] * (1 - k))
    return result


# ---------- 策略基类 ----------
@dataclass
class StrategyResult:
    score: float = 0.0         # 0-100
    signal: str = "weak"       # strong_buy / buy / watch / weak
    reasons: list[str] = field(default_factory=list)
    factor_details: dict = field(default_factory=dict)

class BaseStrategy(ABC):
    """策略基类：所有策略必须实现 score()。"""
    name: str = "base"
    description: str = ""
    category: str = "momentum"  # momentum / trend / volume / pattern / composite

    def __init__(self, params: dict = None):
        self.params = params or {}

    @abstractmethod
    def score(self, quote: dict, kline: list[dict], pipeline: DataPipeline) -> StrategyResult:
        ...

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "params": self.params,
        }


# ---------- 策略 1：隔夜持股法（原有 6 因子） ----------
class OvernightStrategy(BaseStrategy):
    name = "overnight"
    description = "尾盘买入次日开盘卖出，多因子加权打分（6因子：尾盘走强、涨幅适配、振幅适配、放量、均线多头、换手适配）"
    category = "momentum"

    def __init__(self, params=None):
        super().__init__(params)
        self.weights = self.params.get("weights", {
            "late_strength": 30, "pct_fit": 15, "amplitude_fit": 12,
            "volume_expand": 15, "ma_bull": 18, "turnover_fit": 10,
        })

    def score(self, quote, kline, pipeline) -> StrategyResult:
        reasons = []
        factors = {}
        w = self.weights

        # 尾盘走强
        intraday = quote.get("intraday", [])
        late_s = self._late_strength(quote, intraday)
        factors["late_strength"] = late_s

        # 涨幅适配
        pct_s = _bell(quote["pct"], center=3.0, sigma=2.5)
        if quote["pct"] < 0:
            pct_s *= 0.3
        factors["pct_fit"] = min(1.0, pct_s)

        # 振幅适配
        amp_s = _bell(quote.get("amplitude", 0), center=5.0, sigma=2.5)
        factors["amplitude_fit"] = min(1.0, amp_s)

        # 放量
        vr = quote.get("volume_ratio", 0)
        vol_s = 0.2 if vr < 1 else min(1.0, 1 - abs(vr - 1.8) / 2.0)
        factors["volume_expand"] = vol_s

        # 均线多头
        ma_s = self._ma_bull(quote, kline)
        factors["ma_bull"] = ma_s

        # 换手适配
        to = quote.get("turnover", 0)
        to_s = _bell(to, center=6.0, sigma=4.0)
        factors["turnover_fit"] = min(1.0, to_s)

        # 加权得分
        score = (w["late_strength"] * late_s + w["pct_fit"] * factors["pct_fit"] +
                 w["amplitude_fit"] * factors["amplitude_fit"] + w["volume_expand"] * vol_s +
                 w["ma_bull"] * ma_s + w["turnover_fit"] * to_s)

        reasons = [
            f"尾盘拉升{late_s:.0%}" if late_s > 0.5 else f"尾盘信号{late_s:.0%}",
            f"涨幅{quote['pct']:.1f}%({pct_s:.0%})",
            f"振幅{quote.get('amplitude',0):.1f}%({amp_s:.0%})",
            f"量比{vr:.1f}({vol_s:.0%})",
            f"MA多头{ma_s:.0%}",
            f"换手{to:.1f}%({to_s:.0%})",
        ]

        # 生成推荐理由
        rec_parts = []
        if late_s > 0.6:
            rec_parts.append("尾盘资金强势拉升")
        if pct_s > 0.7:
            rec_parts.append(f"涨幅{quote['pct']:.1f}%处于黄金区间")
        if vol_s > 0.7:
            rec_parts.append("放量明显")
        if ma_s > 0.7:
            rec_parts.append("均线多头排列良好")
        recommendation = "、".join(rec_parts) if rec_parts else "多因子综合评分达标"
        factors["_recommendation"] = recommendation

        if score >= 75:
            signal = "strong_buy"
        elif score >= 60:
            signal = "buy"
        elif score >= 45:
            signal = "watch"
        else:
            signal = "weak"

        return StrategyResult(score=round(score, 1), signal=signal,
                              reasons=reasons, factor_details=factors)

    def _late_strength(self, q, intraday):
        if intraday and len(intraday) >= 5:
            win = min(60, len(intraday))
            window = intraday[-win:]
            past, now = window[0]["c"], window[-1]["c"]
            prev = q.get("prev_close", now) or now
            rise_bp = (now - past) / prev * 10000 if prev else 0
            hi = max(b["h"] for b in window)
            near_high = now >= 0.992 * hi
            s = 0.0
            if rise_bp >= 20:
                s += 0.6
            half = len(window) // 2
            f_avg = sum(b["c"] for b in window[:half]) / max(1, half)
            s_avg = sum(b["c"] for b in window[half:]) / max(1, len(window) - half)
            if s_avg >= f_avg:
                s += 0.2
            if near_high:
                s += 0.2
            return min(1.0, s)
        # 近似
        lo, hi = q.get("low", 0), q.get("high", 0)
        if hi > lo:
            pos = (q["price"] - lo) / (hi - lo)
        else:
            pos = 1.0
        return 0.6 if (pos >= 0.85 and q.get("pct", 0) > 0) else 0.25

    def _ma_bull(self, q, kline):
        if not kline or len(kline) < 20:
            return 0.5
        closes = [k["close"] for k in kline]
        ma5, ma10, ma20 = _ma(closes, 5), _ma(closes, 10), _ma(closes, 20)
        if None in (ma5, ma10, ma20):
            return 0.5
        price = q["price"]
        cond = int(price > ma5) + int(ma5 > ma10) + int(ma10 > ma20)
        s = cond / 3.0
        if price > ma5 and price > ma10 and price > ma20:
            s = min(1.0, s + 0.15)
        return min(1.0, s)


# ---------- 策略 2：放量突破 ----------
class VolumeBreakoutStrategy(BaseStrategy):
    name = "volume_breakout"
    description = "量比>2且突破20日高点+均线多头排列，放量上攻选股"
    category = "volume"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        reasons, factors = [], {}
        vr = quote.get("volume_ratio", 0)
        factors["volume_ratio"] = vr

        # 量比 > 1.5
        vol_score = min(1.0, vr / 3.0) if vr >= 1.5 else vr / 3.0
        factors["vol_score"] = vol_score
        reasons.append(f"量比{vr:.1f}")

        # 突破20日高点
        break_score = 0.0
        if kline and len(kline) >= 20:
            high20 = max(k["high"] for k in kline[-20:-1])
            if quote["price"] > high20 * 1.01:
                break_score = 1.0
                reasons.append("突破20日高点")
            elif quote["price"] > high20:
                break_score = 0.6
                reasons.append("接近20日高点")
            else:
                reasons.append("未突破")
        factors["break_score"] = break_score

        # 均线多头
        ma_score = 0.5
        if kline and len(kline) >= 20:
            closes = [k["close"] for k in kline]
            ma5, ma10, ma20 = _ma(closes, 5), _ma(closes, 10), _ma(closes, 20)
            if all(v is not None for v in (ma5, ma10, ma20)):
                cond = int(quote["price"] > ma5) + int(ma5 > ma10) + int(ma10 > ma20)
                ma_score = cond / 3.0
                reasons.append(f"MA多头{cond}/3")
        factors["ma_score"] = ma_score

        # 涨幅适中（2%-7%）
        pct = quote.get("pct", 0)
        pct_score = _bell(pct, center=3.5, sigma=2.0)
        reasons.append(f"涨幅{pct:.1f}%")
        factors["pct_score"] = pct_score

        score = (0.30 * vol_score + 0.30 * break_score + 0.25 * ma_score + 0.15 * pct_score) * 100

        if score >= 75:
            signal = "strong_buy"
        elif score >= 60:
            signal = "buy"
        elif score >= 45:
            signal = "watch"
        else:
            signal = "weak"

        return StrategyResult(score=round(score, 1), signal=signal,
                              reasons=reasons, factor_details=factors)


# ---------- 策略 3：均线缩量回踩 ----------
class MAPullbackStrategy(BaseStrategy):
    name = "ma_pullback"
    description = "均线多头排列下的缩量回踩：价格回调至MA10/MA20附近，缩量企稳后反弹概率高"
    category = "trend"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        reasons, factors = [], {}
        if not kline or len(kline) < 20:
            return StrategyResult(score=0, signal="weak", reasons=["无K线数据"])

        closes = [k["close"] for k in kline]
        volumes = [k.get("volume", 0) for k in kline]
        ma5, ma10, ma20 = _ma(closes, 5), _ma(closes, 10), _ma(closes, 20)
        if None in (ma5, ma10, ma20):
            return StrategyResult(score=0, signal="weak", reasons=["均线数据不足"])

        price = quote["price"]

        # 均线多头检查
        bull = int(ma5 > ma10 > ma20)
        factors["ma_bull"] = bull
        if bull:
            reasons.append("均线多头排列")
        else:
            reasons.append("均线未多头")

        # 回踩距MA10的距离
        dist_ma10 = abs(price - ma10) / ma10 * 100
        factors["dist_ma10"] = dist_ma10
        if dist_ma10 < 2:
            reasons.append(f"贴近MA10({dist_ma10:.1f}%)")
        elif dist_ma10 < 4:
            reasons.append(f"接近MA10({dist_ma10:.1f}%)")
        else:
            reasons.append(f"远离MA10({dist_ma10:.1f}%)")

        # 缩量检查（近5日平均量 < 近20日平均量 * 0.8）
        vol5 = sum(volumes[-5:]) / 5 if len(volumes) >= 5 else 1
        vol20 = sum(volumes[-20:]) / 20
        vol_ratio = vol5 / vol20 if vol20 > 0 else 1
        factors["vol_shrink"] = vol_ratio
        if vol_ratio < 0.7:
            reasons.append("显著缩量")
        elif vol_ratio < 0.9:
            reasons.append("缩量")
        else:
            reasons.append("量能正常")

        # 价格不在高位（距20日高点 < 3%）
        high20 = max(k["high"] for k in kline[-20:-1])
        from_high = (high20 - price) / high20 * 100
        factors["from_high"] = from_high

        # 计分
        bull_score = 1.0 if bull else 0.3
        pullback_score = max(0, 1 - dist_ma10 / 5)  # 越近越高
        shrink_score = max(0, 1 - vol_ratio) if vol_ratio < 1 else 0
        not_overbought = min(1.0, from_high / 3) if from_high > 0 else 0

        score = (0.30 * bull_score + 0.30 * pullback_score +
                 0.20 * shrink_score + 0.20 * not_overbought) * 100

        if score >= 75:
            signal = "strong_buy"
        elif score >= 60:
            signal = "buy"
        elif score >= 45:
            signal = "watch"
        else:
            signal = "weak"

        return StrategyResult(score=round(score, 1), signal=signal,
                              reasons=reasons, factor_details=factors)


# ---------- 策略 4：低波趋势 ----------
class LowVolTrendStrategy(BaseStrategy):
    name = "lowvol_trend"
    description = "低波动率持续上行：波动率低于市场均值但趋势向上，稳健上行选股"
    category = "trend"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        reasons, factors = [], {}
        if not kline or len(kline) < 20:
            return StrategyResult(score=0, signal="weak", reasons=["无K线数据"])

        closes = [k["close"] for k in kline]

        # 趋势强度：近5日 > 近10日 > 近20日均价
        ma5 = _ma(closes, 5) or 0
        ma10 = _ma(closes, 10) or 0
        ma20 = _ma(closes, 20) or 0
        trend_up = int(ma5 > ma10 > ma20)
        factors["trend_up"] = trend_up
        reasons.append("趋势向上" if trend_up else "趋势不明")

        # 波动率（用近20日收益率标准差）
        returns = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes))]
        vol = (sum((r - sum(returns) / len(returns)) ** 2 for r in returns) / len(returns)) ** 0.5
        vol_pct = vol * 100
        factors["volatility"] = vol_pct
        reasons.append(f"日波动率{vol_pct:.2f}%")

        # 低波动率得分（理想1.5%-3%）
        vol_score = _bell(vol_pct, center=2.0, sigma=1.5) if vol_pct < 5 else 0.1
        factors["vol_score"] = vol_score

        # 斜率（近10日线性回归斜率正）
        x_mean = 4.5
        y_mean = sum(closes[-10:]) / 10
        slope = sum((i - x_mean) * (closes[-10 + i] - y_mean) for i in range(10)) / sum((i - x_mean) ** 2 for i in range(10))
        slope_pct = slope / y_mean * 100
        factors["slope"] = slope_pct
        slope_score = min(1.0, max(0, slope_pct / 0.5))
        reasons.append(f"趋势斜率{slope_pct:.2f}%")

        score = (0.30 * trend_up + 0.35 * vol_score + 0.35 * slope_score) * 100

        if score >= 70:
            signal = "strong_buy"
        elif score >= 55:
            signal = "buy"
        elif score >= 40:
            signal = "watch"
        else:
            signal = "weak"

        return StrategyResult(score=round(score, 1), signal=signal,
                              reasons=reasons, factor_details=factors)


# ---------- 策略 5：MACD 金叉 ----------
class MACDCrossStrategy(BaseStrategy):
    name = "macd_cross"
    description = "MACD金叉+零轴上方+放量确认，经典趋势反转信号"
    category = "momentum"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        reasons, factors = [], {}
        if not kline or len(kline) < 26 + 9:
            return StrategyResult(score=0, signal="weak", reasons=["无K线数据"])

        closes = [k["close"] for k in kline]
        volumes = [k.get("volume", 0) for k in kline]

        # MACD 计算
        ema12 = _ema(closes, 12)
        ema26 = _ema(closes, 26)
        if not ema12 or not ema26:
            return StrategyResult(score=0, signal="weak", reasons=["EMA计算失败"])
        dif = [e12 - e26 for e12, e26 in zip(ema12, ema26)]
        dea = _ema(dif, 9)
        if not dea:
            return StrategyResult(score=0, signal="weak", reasons=["DEA计算失败"])
        macd_bar = [(d - e) * 2 for d, e in zip(dif, dea)]

        # 最近金叉检查
        golden_cross_recent = False
        cross_days_ago = 999
        for i in range(len(dif) - 1, max(0, len(dif) - 10), -1):
            if dif[i] > dea[i] and dif[i - 1] <= dea[i - 1]:
                golden_cross_recent = True
                cross_days_ago = len(dif) - 1 - i
                break

        factors["golden_cross"] = golden_cross_recent
        factors["cross_days_ago"] = cross_days_ago
        reasons.append(f"金叉{cross_days_ago}日前" if golden_cross_recent else "无近期金叉")

        # 零轴上方
        above_zero = dif[-1] > 0 and dea[-1] > 0
        factors["above_zero"] = above_zero
        reasons.append("零轴上方" if above_zero else "零轴下方")

        # 放量
        vol5 = sum(volumes[-5:]) / 5
        vol20 = sum(volumes[-20:]) / 20
        vol_expand = vol5 / vol20 if vol20 > 0 else 1
        factors["vol_expand"] = vol_expand
        reasons.append(f"量能{vol_expand:.1f}x" if vol_expand > 1.2 else "量能不足")

        # 计分
        cross_score = max(0, 1 - cross_days_ago / 5) if golden_cross_recent else 0
        zero_score = 1.0 if above_zero else 0.4
        vol_score = min(1.0, vol_expand / 2.0)

        score = (0.40 * cross_score + 0.30 * zero_score + 0.30 * vol_score) * 100

        if score >= 70:
            signal = "strong_buy"
        elif score >= 55:
            signal = "buy"
        elif score >= 40:
            signal = "watch"
        else:
            signal = "weak"

        return StrategyResult(score=round(score, 1), signal=signal,
                              reasons=reasons, factor_details=factors)


# ---------- 策略 6：RSI 超卖反弹 ----------
class RSIOverSoldStrategy(BaseStrategy):
    name = "rsi_oversold"
    description = "RSI超卖（<30）+ 放量止跌，捕捉超跌反弹机会"
    category = "momentum"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        reasons, factors = [], {}
        if not kline or len(kline) < 15:
            return StrategyResult(score=0, signal="weak", reasons=["无K线数据"])

        closes = [k["close"] for k in kline]

        # RSI(14) 计算
        n = 14
        rsi = self._calc_rsi(closes, n)
        if rsi is None:
            return StrategyResult(score=0, signal="weak", reasons=["RSI计算失败"])

        factors["rsi"] = rsi
        if rsi < 25:
            reasons.append(f"RSI严重超卖({rsi:.0f})")
        elif rsi < 35:
            reasons.append(f"RSI超卖({rsi:.0f})")
        else:
            reasons.append(f"RSI{rsi:.0f}")

        # 止跌确认（今日收阳且昨日收阴 或 连续两日收阳）
        if len(kline) >= 3:
            today_up = closes[-1] > closes[-2]
            yesterday_down = closes[-2] < closes[-3]
            stopped = today_up and (yesterday_down or closes[-2] < closes[-3])
            factors["stopped"] = stopped
            reasons.append("止跌企稳" if stopped else "尚未企稳")
        else:
            stopped = False

        # 成交量放大
        volumes = [k.get("volume", 0) for k in kline]
        vol5 = sum(volumes[-5:]) / 5
        vol20 = sum(volumes[-20:]) / 20
        vol_expand = vol5 / vol20 if vol20 > 0 else 1
        factors["vol_expand"] = vol_expand
        reasons.append(f"量能{vol_expand:.1f}x" if vol_expand > 1 else "量能缩")

        # 计分
        rsi_score = max(0, 1 - rsi / 35) if rsi < 35 else 0
        stop_score = 1.0 if stopped else 0.3
        vol_score = min(1.0, vol_expand / 1.5)

        score = (0.50 * rsi_score + 0.25 * stop_score + 0.25 * vol_score) * 100

        if score >= 65:
            signal = "strong_buy"
        elif score >= 50:
            signal = "buy"
        elif score >= 35:
            signal = "watch"
        else:
            signal = "weak"

        return StrategyResult(score=round(score, 1), signal=signal,
                              reasons=reasons, factor_details=factors)

    @staticmethod
    def _calc_rsi(closes: list[float], n: int = 14) -> Optional[float]:
        if len(closes) < n + 1:
            return None
        gains, losses = [], []
        for i in range(1, len(closes)):
            change = closes[i] - closes[i - 1]
            gains.append(max(change, 0))
            losses.append(abs(min(change, 0)))
        avg_gain = sum(gains[-n:]) / n
        avg_loss = sum(losses[-n:]) / n
        if avg_loss < 1e-9:
            return 100.0
        rs = avg_gain / avg_loss
        return 100 - 100 / (1 + rs)


# ---------- 策略 7：BBI 多空指标选股（ZStock少妇战法增强版）----------
class BBIStrategy(BaseStrategy):
    name = "bbi_trend"
    description = "BBI多空指标趋势选股：BBI=(MA3+MA6+MA12+MA24)/4，价格站上BBI且BBI向上倾斜，配合放量确认"
    category = "trend"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        if not kline or len(kline) < 24:
            return StrategyResult(0, "weak", ["数据不足"])
        reasons, factors = [], {}
        closes = [k["close"] for k in kline]
        vols = [k["volume"] for k in kline]
        price = quote["price"]

        # BBI 计算
        ma3 = _ma(closes, 3) or 0
        ma6 = _ma(closes, 6) or 0
        ma12 = _ma(closes, 12) or 0
        ma24 = _ma(closes, 24) or 0
        bbi = (ma3 + ma6 + ma12 + ma24) / 4
        if bbi <= 0:
            return StrategyResult(0, "weak", ["BBI不可用"])

        # 价格相对BBI位置
        price_vs_bbi = (price / bbi - 1) * 100
        bbi_score = _bell(price_vs_bbi, center=2.0, sigma=3.0)
        factors["bbi_position"] = min(1.0, bbi_score)
        reasons.append(f"价距BBI {price_vs_bbi:.1f}%")

        # BBI斜率（5日变化）
        prev_closes = closes[:-5]
        prev_ma3 = _ma(prev_closes, 3) or 0
        prev_ma6 = _ma(prev_closes, 6) or 0
        prev_ma12 = _ma(prev_closes, 12) or 0
        prev_ma24 = _ma(prev_closes, 24) or 0
        prev_bbi = (prev_ma3 + prev_ma6 + prev_ma12 + prev_ma24) / 4
        bbi_slope = (bbi / prev_bbi - 1) * 100 if prev_bbi > 0 else 0
        slope_score = min(1.0, max(0, bbi_slope * 2)) if bbi_slope > 0 else max(0, bbi_slope / 2)
        factors["bbi_slope"] = slope_score
        reasons.append(f"BBI斜率 {bbi_slope:.2f}%")

        # 量能配合
        vol_ma5 = _ma(vols, 5) or 1
        vr = vols[-1] / vol_ma5
        vol_score = min(1.0, max(0, (vr - 0.8) / 1.5))
        factors["vol_confirm"] = vol_score

        score = 100 * (factors["bbi_position"] * 0.4 + factors["bbi_slope"] * 0.35 + vol_score * 0.25)
        signal = "strong_buy" if score >= 75 else ("buy" if score >= 60 else ("watch" if score >= 45 else "weak"))
        return StrategyResult(score=round(score, 1), signal=signal, reasons=reasons, factor_details=factors)


# ---------- 策略 8：布林带收缩突破（低波动爆发）----------
class BollSqueezeStrategy(BaseStrategy):
    name = "boll_squeeze"
    description = "布林带收缩后突破：带宽缩至近期最低20%后价格向上突破上轨，捕捉低波动后的爆发行情"
    category = "momentum"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        if not kline or len(kline) < 30:
            return StrategyResult(0, "weak", ["数据不足"])
        reasons, factors = [], {}
        closes = [k["close"] for k in kline]
        price = quote["price"]
        n = len(closes)

        # 计算布林带（20日）
        bb_n = 20
        sma20 = _ma(closes, bb_n) or 0
        if sma20 <= 0:
            return StrategyResult(0, "weak", ["SMA不可用"])
        recent = closes[-bb_n:]
        std20 = (sum((x - sma20) ** 2 for x in recent) / bb_n) ** 0.5
        upper = sma20 + 2 * std20
        lower = sma20 - 2 * std20
        bandwidth = (upper - lower) / sma20  # 带宽

        # 历史带宽（30日最低）
        hist_bandwidths = []
        for i in range(30, n + 1):
            win = closes[i - 30:i]
            sma = sum(win[-bb_n:]) / bb_n
            std = (sum((x - sma) ** 2 for x in win[-bb_n:]) / bb_n) ** 0.5
            hist_bandwidths.append((sma + 2 * std - (sma - 2 * std)) / sma)
        if not hist_bandwidths:
            return StrategyResult(0, "weak", ["无历史带宽"])
        min_bw = min(hist_bandwidths)
        squeeze_pct = (bandwidth / min_bw - 1) * 100 if min_bw > 0 else 100

        # 收缩评分：带宽在最低值的120%以内
        squeeze_score = max(0, min(1.0, 2 - bandwidth / min_bw)) if min_bw > 0 else 0
        factors["squeeze"] = squeeze_score
        reasons.append(f"带宽{squeeze_pct:.0f}%({bandwidth*100:.1f}%)")

        # 突破上轨
        breakout = price > upper if upper > 0 else False
        if breakout:
            breakout_score = min(1.0, (price / upper - 1) * 10)
        else:
            breakout_score = 0
        factors["breakout"] = breakout_score
        if breakout:
            reasons.append(f"突破上轨{(price/upper-1)*100:.1f}%")

        # 量能确认
        vols = [k["volume"] for k in kline]
        vol_ma5 = _ma(vols, 5) or 1
        vol_ratio = vols[-1] / vol_ma5
        vol_score = min(1.0, vol_ratio / 2.0)
        factors["vol"] = vol_score

        score = 100 * (squeeze_score * 0.4 + breakout_score * 0.4 + vol_score * 0.2)
        signal = "strong_buy" if score >= 70 else ("buy" if score >= 55 else ("watch" if score >= 40 else "weak"))
        return StrategyResult(score=round(score, 1), signal=signal, reasons=reasons, factor_details=factors)


# ---------- 策略 9：量价突破+KDJ 共振（TePu 战法）----------
class BreakoutKDJStrategy(BaseStrategy):
    name = "breakout_kdj"
    description = "放量突破前高+KDJ金叉共振：股价突破N日高点且放量，同时KDJ金叉确认，双重信号过滤假突破"
    category = "volume"

    def score(self, quote, kline, pipeline) -> StrategyResult:
        if not kline or len(kline) < 20:
            return StrategyResult(0, "weak", ["数据不足"])
        reasons, factors = [], {}
        price = quote["price"]
        closes = [k["close"] for k in kline]
        highs = [k["high"] for k in kline]
        lows = [k["low"] for k in kline]
        vols = [k["volume"] for k in kline]

        # KDJ 计算（9,3,3）
        kdj_n = 9
        if len(closes) < kdj_n + 2:
            return StrategyResult(0, "weak", ["KDJ数据不足"])
        recent_closes = closes[-(kdj_n + 2):]
        recent_highs = highs[-(kdj_n + 2):]
        recent_lows = lows[-(kdj_n + 2):]
        k_list, d_list = [], []
        for i in range(kdj_n - 1, len(recent_closes)):
            hh = max(recent_highs[i - kdj_n + 1:i + 1])
            ll = min(recent_lows[i - kdj_n + 1:i + 1])
            rsv = ((recent_closes[i] - ll) / (hh - ll)) * 100 if hh != ll else 50
            prev_k = k_list[-1] if k_list else 50
            prev_d = d_list[-1] if d_list else 50
            k_list.append(prev_k * 2 / 3 + rsv / 3)
            d_list.append(prev_d * 2 / 3 + k_list[-1] / 3)
        k_val = k_list[-1] if k_list else 50
        d_val = d_list[-1] if d_list else 50
        prev_k = k_list[-2] if len(k_list) >= 2 else k_val
        prev_d = d_list[-2] if len(d_list) >= 2 else d_val

        # KDJ金叉
        golden = (prev_k <= prev_d and k_val > d_val) or (k_val > d_val and k_val < 30)
        kdj_score = min(1.0, max(0, (k_val - 20) / 50))
        if golden:
            reasons.append(f"KDJ金叉 K={k_val:.1f} D={d_val:.1f}")
            kdj_score += 0.3
        factors["kdj"] = min(1.0, kdj_score)

        # 放量突破 N 日高点
        n_days = 10
        high_n = max(highs[-n_days - 1:-1])  # 不含今日
        vol_ma5 = _ma(vols, 5) or 1
        today_vol = vols[-1]
        vol_ratio = today_vol / vol_ma5

        breakout = price >= high_n * 0.98  # 接近或突破
        breakout_score = 0
        if breakout:
            breakout_score = min(1.0, (price / high_n - 1) * 5 + 0.5)
            reasons.append(f"突破{high_n:.2f}({n_days}日高)")
        factors["breakout"] = breakout_score

        # 量能
        vol_score = min(1.0, vol_ratio / 2.5)
        if vol_ratio >= 1.5:
            reasons.append(f"放量{vol_ratio:.1f}倍")
        factors["volume"] = vol_score

        score = 100 * (factors["kdj"] * 0.35 + breakout_score * 0.35 + vol_score * 0.3)
        signal = "strong_buy" if score >= 70 else ("buy" if score >= 55 else ("watch" if score >= 40 else "weak"))
        return StrategyResult(score=round(score, 1), signal=signal, reasons=reasons, factor_details=factors)


# ---------- 自定义策略引擎 ----------
class CustomStrategyEngine:
    """根据用户 JSON 条件生成策略。支持简单条件表达式。"""

    OPERATORS = {
        "gt": lambda a, b: a > b,
        "lt": lambda a, b: a < b,
        "gte": lambda a, b: a >= b,
        "lte": lambda a, b: a <= b,
        "eq": lambda a, b: abs(a - b) < 1e-6,
        "between": lambda a, b: b[0] <= a <= b[1],
    }

    @classmethod
    def from_config(cls, config: dict) -> Optional[BaseStrategy]:
        """从配置创建一个自定义策略。"""
        conditions = config.get("conditions", [])
        if not conditions:
            return None
        name = config.get("name", "custom")
        desc = config.get("description", "")

        class CustomStrategy(BaseStrategy):
            def __init__(self_):
                super().__init__()
                self_.name = name
                self_.description = desc
                self_.category = "composite"
                self_.conditions = conditions

            def score(self_, quote, kline, pipeline) -> StrategyResult:
                reasons, factors = [], {}
                total_score = 0.0
                total_weight = 0

                for cond in self_.conditions:
                    factor_key = cond.get("factor", "")
                    operator = cond.get("operator", "gt")
                    value = cond.get("value", 0)
                    weight = cond.get("weight", 1)
                    total_weight += weight

                    # 提取因子值
                    actual = self_._extract_factor(factor_key, quote, kline)
                    if actual is None:
                        continue

                    # 判断条件
                    op_func = cls.OPERATORS.get(operator)
                    if op_func:
                        passed = op_func(actual, value)
                    else:
                        passed = False

                    factor_score = 1.0 if passed else 0.0
                    total_score += factor_score * weight
                    factors[factor_key] = actual
                    reasons.append(f"{factor_key}={actual:.2f}{'✓' if passed else '✗'}")

                if total_weight > 0:
                    final = (total_score / total_weight) * 100
                else:
                    final = 0

                if final >= 70:
                    signal = "strong_buy"
                elif final >= 55:
                    signal = "buy"
                elif final >= 40:
                    signal = "watch"
                else:
                    signal = "weak"

                return StrategyResult(score=round(final, 1), signal=signal,
                                      reasons=reasons, factor_details=factors)

            def _extract_factor(self_, key: str, quote: dict, kline: list[dict]) -> Optional[float]:
                # 支持常见因子提取
                if key == "pct":
                    return quote.get("pct", 0)
                if key == "amplitude":
                    return quote.get("amplitude", 0)
                if key == "turnover":
                    return quote.get("turnover", 0)
                if key == "volume_ratio":
                    return quote.get("volume_ratio", 0)
                if key == "float_mv":
                    return quote.get("float_mv", 0)
                if key == "price":
                    return quote.get("price", 0)
                if key == "rsi" and kline and len(kline) >= 15:
                    closes = [k["close"] for k in kline]
                    return RSIOverSoldStrategy._calc_rsi(closes, 14)
                if key.startswith("ma") and kline:
                    n = int(key.replace("ma", ""))
                    closes = [k["close"] for k in kline]
                    return _ma(closes, n)
                if key == "dist_ma20" and kline and len(kline) >= 20:
                    closes = [k["close"] for k in kline]
                    ma20 = _ma(closes, 20)
                    if ma20:
                        return (quote["price"] - ma20) / ma20 * 100
                return None

        return CustomStrategy()


# ---------- 策略注册表与引擎 ----------
class StrategyEngine:
    """策略引擎：注册/管理所有策略，执行批量选股。"""

    BUILTIN_STRATEGIES = [
        OvernightStrategy,
        VolumeBreakoutStrategy,
        MAPullbackStrategy,
        LowVolTrendStrategy,
        MACDCrossStrategy,
        RSIOverSoldStrategy,
        BBIStrategy,
        BollSqueezeStrategy,
        BreakoutKDJStrategy,
    ]

    def __init__(self, config: dict, pipeline: DataPipeline):
        self.cfg = config
        self.pipeline = pipeline
        self.strategies: list[BaseStrategy] = []
        self._init_strategies()

    def _init_strategies(self):
        """初始化内置 + 自定义策略。"""
        # 内置策略
        strategy_configs = self.cfg.get("strategies", [])
        for cls in self.BUILTIN_STRATEGIES:
            # 找对应配置
            cfg = next((s for s in strategy_configs if s.get("name") == cls.name), {})
            if cfg.get("enabled", True):
                self.strategies.append(cls(params=cfg.get("params", {})))

        # 自定义策略
        custom_configs = [s for s in strategy_configs if s.get("name") not in [c.name for c in self.BUILTIN_STRATEGIES]]
        for cc in custom_configs:
            custom = CustomStrategyEngine.from_config(cc)
            if custom:
                self.strategies.append(custom)

    def list_strategies(self) -> list[dict]:
        return [s.to_dict() for s in self.strategies]

    def add_custom_strategy(self, config: dict) -> Optional[BaseStrategy]:
        """添加自定义策略。"""
        custom = CustomStrategyEngine.from_config(config)
        if custom:
            self.strategies.append(custom)
        return custom

    def remove_strategy(self, name: str) -> bool:
        """移除策略（内置策略不可删除）。"""
        for i, s in enumerate(self.strategies):
            if s.name == name:
                if name in [c.name for c in self.BUILTIN_STRATEGIES]:
                    return False  # 内置不可删
                self.strategies.pop(i)
                return True
        return False

    def screen(self, codes: list[str], strategy_filter: str = "all", is_closed: bool = False) -> tuple[list[dict], dict[str, list]]:
        """
        执行选股。
        strategy_filter: "all" 或策略名
        is_closed: 是否休市（休市时跳过实时依赖过滤器）
        返回 (合并结果, {策略名: 该策略的结果列表})
        """
        import time as _t
        _t0 = _t.time()
        # ---- 阶段0: 全市场行情 (东方财富 clist, 单请求, 休市/开盘均可用, 真实非模拟) ----
        quotes = self._build_market_quotes(codes)
        if not quotes:
            return [], {}
        # ---- 阶段1: 廉价预过滤 -> 短名单 (控制 K 线拉取数量, 覆盖全市场) ----
        prefiltered = [c for c, q in quotes.items() if self._pass_prefilter(q)]
        max_k = self.cfg.get("screen", {}).get("max_kline_shortlist", 1500)
        shortlist = prefiltered
        if len(shortlist) > max_k:
            shortlist.sort(key=lambda c: abs(quotes[c].get("pct", 0)) + quotes[c].get("turnover", 0), reverse=True)
            shortlist = shortlist[:max_k]
        print(f"[screen] 预过滤通过 {len(prefiltered)}/{len(quotes)} 只, 取短名单 {len(shortlist)} 只 (上限 {max_k})")
        # ---- 并行预拉 K 线 (每只股票仅拉一次, 复用于全部策略, 杜绝 N×策略 次串行网络请求) ----
        # 优先读本地 DuckDB（零网络）；缺失再回退网络
        import time as _time
        from concurrent.futures import ThreadPoolExecutor, as_completed
        _store = None
        try:
            from backend.services.market_store import MarketStore
            _store = MarketStore()
        except Exception:
            _store = None
        def _warm(code):
            try:
                if _store is not None:
                    kl = _store.get_daily(code, 120)
                    if kl and len(kl) >= 20:
                        return code, kl
                kl = self.pipeline.fetch_daily_kline(code, 60)
                if not kl:  # 新浪并发限流时空响应, 退避后重试一次
                    _time.sleep(0.4)
                    kl = self.pipeline.fetch_daily_kline(code, 60)
                return code, kl
            except Exception:
                return code, []
        kline_map = {}
        with ThreadPoolExecutor(max_workers=8) as _ex:
            futs = {_ex.submit(_warm, c): c for c in shortlist}
            for fut in as_completed(futs):
                try:
                    c, kl = fut.result(timeout=15)
                    kline_map[c] = kl
                except Exception:
                    pass
        ready = sum(1 for v in kline_map.values() if v)
        print(f"[screen] 全市场预过滤后短名单: {len(shortlist)} 只 (总行情 {len(quotes)} 只), K线就绪 {ready} 只")

        # 根据策略过滤
        active = self.strategies
        if strategy_filter != "all":
            active = [s for s in self.strategies if s.name == strategy_filter]

        by_strategy = {}
        for strategy in active:
            candidates = []
            for code in shortlist:
                kline = kline_map.get(code)
                if not kline:
                    continue
                q = quotes[code]
                q["intraday"] = []
                result = strategy.score(q, kline, self.pipeline)
                if result.score > 0:
                    # 找出最高分因子作为触发条件
                    numeric_factors = {k: v for k, v in result.factor_details.items() if isinstance(v, (int, float)) and not k.startswith("_")}
                    top_factor = max(numeric_factors.items(), key=lambda x: x[1]) if numeric_factors else ("综合", 0)
                    trigger_cond = f"{top_factor[0]}({top_factor[1]:.0f}分)"
                    # 行业信息
                    industry = q.get("industry", "")
                    if not industry:
                        try:
                            # 从历史数据中获取
                            pass
                        except Exception:
                            pass
                    candidates.append({
                        "code": code,
                        "name": q["name"],
                        "price": q["price"],
                        "pct": q["pct"],
                        "amplitude": q.get("amplitude", 0),
                        "turnover": q.get("turnover", 0),
                        "volume_ratio": q.get("volume_ratio", 0),
                        "float_mv": q.get("float_mv", 0),
                        "high": q.get("high", 0),
                        "low": q.get("low", 0),
                        "amount": q.get("amount", 0),
                        "score": result.score,
                        "signal": result.signal,
                        "reasons": result.reasons if not is_closed else [f"[休市]{r}" for r in result.reasons],
                        "factors": result.factor_details,
                        "strategy": strategy.name,
                        "industry": industry,
                        "trigger_condition": trigger_cond,
                        "trigger_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S") if not is_closed else f"休市({datetime.now().strftime('%m-%d %H:%M')})",
                    })
            candidates.sort(key=lambda x: x["score"], reverse=True)
            by_strategy[strategy.name] = candidates  # 不再截断, 展示全部命中

        # 合并去重
        merged = self._merge_results(by_strategy)
        print(f"[screen] 完成: 全市场 {len(quotes)} 只 -> 短名单 {len(shortlist)} -> 命中 {len(merged)} 只, 耗时 {_t.time()-_t0:.1f}s")
        return merged, by_strategy

    # ---------- 全市场行情构建 ----------
    def _build_market_quotes(self, universe_codes: list[str]) -> dict:
        """用东方财富 clist 全市场快照构建行情字典 (替代腾讯实时批量, 休市/开盘均可用)。"""
        try:
            all_codes = self.pipeline.fetch_all_codes()
            if not all_codes:
                raise RuntimeError("clist 返回空")
            uni = set()
            for c in universe_codes:
                uni.add(c)
                uni.add(c.replace("sh", "").replace("sz", ""))
            out = {}
            for it in all_codes:
                raw = it.get("code", "")
                if not raw:
                    continue
                prefix = "sh" if raw.startswith(("6", "9")) else "sz"
                full = prefix + raw
                if full not in uni and raw not in uni:
                    continue
                out[full] = {
                    "code": full,
                    "name": it.get("name", raw),
                    "price": it.get("price", 0) or 0,
                    "pct": it.get("pct", 0) or 0,
                    "prev_close": it.get("prev_close", 0) or 0,
                    "open": it.get("open", 0) or 0,
                    "high": it.get("high", 0) or 0,
                    "low": it.get("low", 0) or 0,
                    "amplitude": it.get("amplitude", 0) or 0,
                    "turnover": it.get("turnover", 0) or 0,
                    "volume_ratio": it.get("volume_ratio", 0) or 0,
                    "float_mv": it.get("float_mv", 0) or 0,
                    "amount": it.get("amount", 0) or 0,
                    "limit_up": it.get("limit_up", 0) or 0,
                    "limit_down": 0,
                    "industry": "",
                }
            if out:
                return out
        except Exception as e:
            print(f"[screen] clist 行情获取失败, 尝试 Sina 实时: {e}")
        # 主路径 clist 为空/失败 -> Sina 批量实时 (本环境可用, 休市返回上一交易日)
        try:
            out = self._build_quotes_from_sina(list(universe_codes))
            if out:
                return out
        except Exception as e:
            print(f"[screen] Sina 实时失败, 回退 K线构建: {e}")
        # 应急回退: 用 Sina K线并行构建全 universe 行情 (不限于8只)
        return self._build_quotes_from_kline(universe_codes)

    def _build_quotes_from_kline(self, universe_codes: list[str]) -> dict:
        """应急: 用 Sina K线并行构建行情 (兜底, 主路径不走)。"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        name_map = {}
        try:
            import json as _j
            fp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "data", "stock_index.json")
            if os.path.exists(fp):
                with open(fp) as _f:
                    _idx = _j.load(_f)
                for c, v in _idx.items():
                    name_map[c] = v.get("_n", c) if isinstance(v, dict) else (str(v) if v else c)
        except Exception:
            pass
        def _build_one(code):
            try:
                kline = self.pipeline.fetch_daily_kline(code, 3)
                if kline and len(kline) >= 2:
                    last = kline[-1]
                    prev = kline[-2]
                    return code, {
                        "code": code, "name": name_map.get(code, code),
                        "price": last["close"], "pct": (last["close"] / prev["close"] - 1) * 100,
                        "prev_close": prev["close"], "open": last.get("open", last["close"]),
                        "high": last.get("high", last["close"]), "low": last.get("low", last["close"]),
                        "amplitude": ((last.get("high", last["close"]) - last.get("low", last["close"])) / prev["close"] * 100) if prev.get("close") else 0,
                        "turnover": 0, "volume_ratio": 1, "float_mv": 0, "amount": 0,
                        "limit_up": 0, "limit_down": 0, "industry": "",
                    }
            except Exception:
                pass
            return code, None
        out = {}
        batch = universe_codes[:200]  # 兜底, 不限于8只
        with ThreadPoolExecutor(max_workers=16) as ex:
            futs = {ex.submit(_build_one, c): c for c in batch}
            for fut in as_completed(futs, timeout=60):
                try:
                    code, q = fut.result(timeout=10)
                    if q:
                        out[code] = q
                except Exception:
                    pass
        return out

    def _build_quotes_from_sina(self, codes: list[str]) -> dict:
        """用新浪批量实时行情 (hq.sinajs.cn) 构建全市场行情。
        本环境 EastMoney/Tencent 不可用时作为主行情源；休市返回上一交易日收盘。
        提供 price/open/high/low/prev_close/pct/amplitude/amount; turnover/volume_ratio/float_mv 未知(置0)。"""
        import urllib.request
        from concurrent.futures import ThreadPoolExecutor
        out = {}
        def _fetch_batch(batch):
            qlist = ",".join(batch)
            url = f"https://hq.sinajs.cn/list={qlist}"
            req = urllib.request.Request(url, headers={
                "Referer": "https://finance.sina.com.cn",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            })
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    text = r.read().decode("gbk", "replace")
                for line in text.strip().split("\n"):
                    if "hq_str_" not in line:
                        continue
                    try:
                        key = line.split("hq_str_", 1)[1].split("=", 1)[0]
                        body = line.split('="', 1)[1].rsplit('";', 1)[0]
                    except Exception:
                        continue
                    parts = body.split(",")
                    if len(parts) < 10:
                        continue
                    name = parts[0]
                    try:
                        openp = float(parts[1]); prev = float(parts[2]); price = float(parts[3])
                        high = float(parts[4]); low = float(parts[5])
                    except Exception:
                        continue
                    if price <= 0 or prev <= 0:
                        continue
                    pct = (price / prev - 1) * 100
                    amp = ((high - low) / prev * 100) if prev else 0
                    try:
                        amount = float(parts[9])
                    except Exception:
                        amount = 0
                    out[key] = {
                        "code": key, "name": name, "price": price, "pct": pct,
                        "prev_close": prev, "open": openp, "high": high, "low": low,
                        "amplitude": amp, "turnover": 0, "volume_ratio": 0,
                        "float_mv": 0, "amount": amount,
                        "limit_up": 0, "limit_down": 0, "industry": "",
                    }
            except Exception as e:
                print(f"[sina] batch fail: {e}")
        batches = [codes[i:i + 200] for i in range(0, len(codes), 200)]
        with ThreadPoolExecutor(max_workers=10) as ex:
            list(ex.map(_fetch_batch, batches))
        return out

    def _pass_prefilter(self, q: dict) -> bool:
        """通用预过滤: 涨跌停/振幅/涨跌幅方向; 流动性(换手/量比/市值)未知(=0)时跳过, 已知时严格过滤。"""
        scfg = self.cfg.get("screen", {})
        if q.get("limit_up") and q["price"] >= q["limit_up"] - 1e-6:
            return False
        if q.get("limit_down") and q["price"] <= q["limit_down"] + 1e-6:
            return False
        fmv = q.get("float_mv", 0)
        if fmv:
            if not (scfg.get("min_float_mv", 30) <= fmv <= scfg.get("max_float_mv", 1200)):
                return False
        to = q.get("turnover", 0)
        if to:
            if not (scfg.get("min_turnover", 1.5) <= to <= scfg.get("max_turnover", 18.0)):
                return False
        vr = q.get("volume_ratio", 0)
        if vr:
            if vr < scfg.get("min_volume_ratio", 1.0):
                return False
        amp = q.get("amplitude", 0)
        if not (0.5 <= amp <= 12.0):
            return False
        pct = q.get("pct", 0)
        if not (-9.5 <= pct <= 9.5):
            return False
        return True

    def _merge_results(self, by_strategy: dict[str, list]) -> list[dict]:
        """多策略结果合并：去重，取最高分；并过滤掉低分弱信号。"""
        seen = {}
        for strat_name, candidates in by_strategy.items():
            for c in candidates:
                code = c["code"]
                if code not in seen or c["score"] > seen[code]["score"]:
                    seen[code] = c
        result = sorted(seen.values(), key=lambda x: x["score"], reverse=True)
        min_score = self.cfg.get("screen", {}).get("min_score", 50)
        result = [c for c in result if c["score"] >= min_score]
        return result  # 展示全部达标命中 (不再截断上限)

    def _pass_hard(self, q: dict, is_closed: bool = False) -> bool:
        scfg = self.cfg.get("screen", {})
        # 涨跌停（始终过滤）
        if q.get("limit_up") and q["price"] >= q["limit_up"] - 1e-6:
            return False
        if q.get("limit_down") and q["price"] <= q["limit_down"] + 1e-6:
            return False
        pct = q.get("pct", 0)
        amp = q.get("amplitude", 0)
        to = q.get("turnover", 0)
        vr = q.get("volume_ratio", 0)
        fmv = q.get("float_mv", 0)

        # 休市时：跳过实时依赖的过滤器（量比、换手率数据不准）
        if not (scfg.get("min_pct", 0.5) <= pct <= scfg.get("max_pct", 7.0)):
            if not is_closed:
                return False
            # 休市放宽：允许更宽的涨跌幅范围（-3%~10%）
            if not (-3.0 <= pct <= 10.0):
                return False
        if not (scfg.get("min_amplitude", 2.0) <= amp <= scfg.get("max_amplitude", 9.0)):
            if not is_closed:
                return False
            # 休市放宽：允许更宽振幅范围
            if not (0.5 <= amp <= 12.0):
                return False
        if not is_closed:
            if not (scfg.get("min_turnover", 1.5) <= to <= scfg.get("max_turnover", 18.0)):
                return False
            if vr < scfg.get("min_volume_ratio", 1.0):
                return False
        if fmv and not (scfg.get("min_float_mv", 30) <= fmv <= scfg.get("max_float_mv", 1200)):
            return False
        return True

    # 个股基本面缓存（内存，1小时TTL）
    _profile_cache: dict = {}
    _PROFILE_TTL = 3600

    @classmethod
    def _fetch_stock_profile(cls, code: str) -> dict:
        """从东方财富 API 获取个股基本面数据（板块、市值等），带内存缓存。"""
        import time, json, urllib.request
        now = time.time()
        cached = cls._profile_cache.get(code)
        if cached and (now - cached[0]) < cls._PROFILE_TTL:
            return cached[1]

        profile = {"sector": "", "industry_em": "", "total_shares": 0, "float_shares": 0, "total_mv": 0, "concepts": []}
        clean = code.replace("sh", "").replace("sz", "")

        # 1. push2 基本面数据（可能失败，不影响后续）
        try:
            market = "1" if code.startswith("sh") else "0"
            url = (f"https://push2.eastmoney.com/api/qt/stock/get?"
                   f"secid={market}.{clean}&fields=f57,f58,f84,f85,f86,f127,f128")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://quote.eastmoney.com/",
            })
            with urllib.request.urlopen(req, timeout=5) as r:
                raw = r.read().decode("utf-8", errors="replace")
            d = json.loads(raw).get("data", {})
            if d:
                profile.update({
                    "sector": d.get("f128", "") or "",
                    "industry_em": d.get("f127", "") or "",
                    "total_shares": round((d.get("f84", 0) or 0) / 1e8, 2),
                    "float_shares": round((d.get("f85", 0) or 0) / 1e8, 2),
                    "total_mv": round((d.get("f86", 0) or 0) / 1e4, 2),
                })
        except Exception:
            pass

        # 2. 概念板块（独立于 push2，即使 push2 失败也能获取）
        try:
            std_code = ("SH" if code.startswith("sh") else "SZ") + clean
            concept_url = f"https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax?code={std_code}"
            creq = urllib.request.Request(concept_url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://emweb.securities.eastmoney.com/",
            })
            with urllib.request.urlopen(creq, timeout=3) as cr:
                cdata = json.loads(cr.read().decode("utf-8", errors="replace"))
            boards = cdata.get("ssbk", []) if isinstance(cdata, dict) else []
            concepts = []
            for item in boards:
                name = item.get("BOARD_NAME", "")
                if name and name.endswith("板块"):
                    concepts.append(name)
            for item in boards:
                name = item.get("BOARD_NAME", "")
                if name and name not in concepts:
                    concepts.append(name)
            profile["concepts"] = concepts[:5]
        except Exception:
            pass

        cls._profile_cache[code] = (now, profile)
        return profile

    def analyze_single(self, code: str, old_fetcher=None) -> dict:
        """单股深度分析。并行获取数据以加速加载。"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        # 标准化代码：确保有 sh/sz 前缀
        clean = code.replace("sh", "").replace("sz", "")
        if not code.startswith(("sh", "sz")):
            prefix = "sh" if clean.startswith(("6", "9")) else "sz"
            code = prefix + clean

        # --- 并行获取 K线/分时/实时行情/基本面 ---
        def _fetch_kline():
            return self.pipeline.fetch_daily_kline(code, 120)
        def _fetch_intraday():
            return self.pipeline.fetch_intraday(code)
        def _fetch_realtime():
            if old_fetcher:
                try:
                    rt = old_fetcher.get_realtime([code])
                    q = rt.get(code)
                    if q:
                        return q
                except Exception:
                    pass
            rt = self.pipeline.fetch_realtime_batch([code])
            return rt.get(code)
        def _fetch_profile():
            return self._fetch_stock_profile(code)

        kline = intraday = None
        q = None
        profile = {}
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {
                "kline": ex.submit(_fetch_kline),
                "intraday": ex.submit(_fetch_intraday),
                "realtime": ex.submit(_fetch_realtime),
                "profile": ex.submit(_fetch_profile),
            }
            kline = futs["kline"].result(timeout=10)
            intraday = futs["intraday"].result(timeout=10)
            q = futs["realtime"].result(timeout=10)
            profile = futs["profile"].result(timeout=5)

        # 无实时数据时用 K 线补 + 名称查行业索引
        if not q:
            name = code
            try:
                idx = old_fetcher.get_industry_index(allow_network=False) if old_fetcher else {}
                entry = idx.get(code, idx.get(clean, ""))
                if isinstance(entry, dict):
                    name = entry.get('_n', code)
                elif entry:
                    name = str(entry)
            except Exception:
                pass
            q = {"code": code, "name": name, "price": 0, "pct": 0, "prev_close": 0,
                 "open": 0, "high": 0, "low": 0, "amplitude": 0,
                 "turnover": 0, "volume_ratio": 0, "float_mv": 0, "amount": 0}
        else:
            # 如果名称还是代码，从行业索引查找
            if not q.get("name") or q["name"] == code or q["name"] == clean:
                try:
                    if old_fetcher:
                        idx = old_fetcher.get_industry_index(allow_network=False)
                        entry = idx.get(code, idx.get(clean, ""))
                        if isinstance(entry, dict):
                            q["name"] = entry.get('_n', q.get("name", code))
                        elif entry:
                            q["name"] = str(entry)
                except Exception:
                    pass

        if kline and not q.get("price"):
            last = kline[-1]
            q["price"] = last["close"]
            q["prev_close"] = kline[-2]["close"] if len(kline) >= 2 else last["close"]
            q["high"] = last["high"]
            q["low"] = last["low"]
            q["open"] = last["open"]
            q["amount"] = q.get("amount", 0) or (last.get("volume", 0) * q["price"] / 1e8)

        # 板块/行业：从 F10 ssbk 数据中分离地域板和行业分类
        concepts = profile.get("concepts", [])
        industry = profile.get("industry_em", "")

        # 从概念列表中分离地域板块和行业
        region_board = ""  # 地域板块（如"贵州板块"）
        industry_from_f10 = ""  # F10 中的行业分类

        for c in concepts:
            if c.endswith("板块"):
                if not region_board:
                    region_board = c[:-2]  # 去掉"板块"后缀
            elif not industry_from_f10 and not c.endswith(("股", "龙头", "风格")):
                # 排除标签类（大盘股、权重股、行业龙头、消费风格等）
                industry_from_f10 = c

        # sector 用地域板块
        sector = region_board or profile.get("sector", "") or ""

        # industry 优先 push2，其次 F10 行业，最后 Sina
        industry = industry or industry_from_f10 or ""
        if not industry and old_fetcher:
            try:
                industry = old_fetcher.get_stock_industry(code) or ""
            except Exception:
                pass

        # 计算指标
        indicators = ScreenerIndicators.calc_all(kline) if kline else None

        # 用所有策略评分
        strategy_scores = {}
        for s in self.strategies:
            result = s.score(q, kline, self.pipeline)
            strategy_scores[s.name] = {
                "score": result.score, "signal": result.signal, "reasons": result.reasons,
            }

        return {
            "code": code, "name": q.get("name", code),
            "price": q.get("price", 0), "pct": q.get("pct", 0),
            "prev_close": q.get("prev_close", 0), "open": q.get("open", 0),
            "high": q.get("high", 0), "low": q.get("low", 0),
            "amplitude": q.get("amplitude", 0) or (round((q.get("high", 0) - q.get("low", 0)) / q.get("prev_close", 1) * 100, 2) if q.get("prev_close", 0) > 0 else 0),
            "turnover": q.get("turnover", 0),
            "volume_ratio": q.get("volume_ratio", 0),
            "float_mv": q.get("float_mv", 0),
            "amount": q.get("amount", 0),
            "sector": sector,
            "industry": industry,
            "total_mv": profile.get("total_mv", 0),
            "total_shares": profile.get("total_shares", 0),
            "float_shares": profile.get("float_shares", 0),
            "limit_up": q.get("limit_up", 0), "limit_down": q.get("limit_down", 0),
            "kline": kline, "intraday": intraday,
            "intraday_realtime": self.pipeline.is_trading_now(),
            "indicators": indicators,
            "strategy_scores": strategy_scores,
        }


class ScreenerIndicators:
    """技术指标计算工具类（从老 screener.py 提取）。"""

    @classmethod
    def calc_all(cls, kline: list[dict]) -> dict:
        if not kline or len(kline) < 26:
            return {}
        return {
            "macd": cls._macd(kline),
            "kdj": cls._kdj(kline),
            "rsi": cls._rsi(kline),
            "boll": cls._boll(kline),
            "wr": cls._wr(kline),
        }

    @classmethod
    def _macd(cls, kline, fast=12, slow=26, signal=9):
        if len(kline) < slow + signal:
            return None
        closes = [k["close"] for k in kline]
        ema12 = _ema(closes, fast)
        ema26 = _ema(closes, slow)
        dif = [e12 - e26 for e12, e26 in zip(ema12, ema26)]
        dea = _ema(dif, signal)
        macd_bar = [(d - e) * 2 for d, e in zip(dif, dea)]
        n = min(30, len(dif))
        return {"dif": dif[-n:], "dea": dea[-n:], "macd": macd_bar[-n:],
                "dates": [k["date"] for k in kline[-n:]]}

    @classmethod
    def _kdj(cls, kline, n=9):
        if len(kline) < n:
            return None
        k_vals, d_vals, j_vals = [], [], []
        pk, pd = 50.0, 50.0
        for i in range(len(kline)):
            if i < n - 1:
                k_vals.append(50.0); d_vals.append(50.0); j_vals.append(50.0)
                continue
            window = kline[max(0, i - n + 1):i + 1]
            hn, ln = max(w["high"] for w in window), min(w["low"] for w in window)
            close = kline[i]["close"]
            rsv = (close - ln) / (hn - ln) * 100 if hn > ln else 50.0
            k = rsv / 3 + pk * 2 / 3
            d = k / 3 + pd * 2 / 3
            j = 3 * k - 2 * d
            k_vals.append(k); d_vals.append(d); j_vals.append(j)
            pk, pd = k, d
        nn = min(30, len(k_vals))
        return {"k": k_vals[-nn:], "d": d_vals[-nn:], "j": j_vals[-nn:],
                "dates": [k["date"] for k in kline[-nn:]]}

    @classmethod
    def _rsi(cls, kline, n=14):
        if len(kline) < n + 1:
            return None
        closes = [k["close"] for k in kline]
        rsi_vals = []
        pavg_gain, pavg_loss = None, None
        for i in range(1, len(closes)):
            change = closes[i] - closes[i - 1]
            gain = max(change, 0); loss = abs(min(change, 0))
            if pavg_gain is None:
                if i < n:
                    continue
                window = [closes[j] - closes[j - 1] for j in range(1, n + 1)]
                pavg_gain = sum(max(x, 0) for x in window) / n
                pavg_loss = sum(abs(min(x, 0)) for x in window) / n
            else:
                pavg_gain = (pavg_gain * (n - 1) + gain) / n
                pavg_loss = (pavg_loss * (n - 1) + loss) / n
            rs = pavg_gain / max(pavg_loss, 0.001)
            rsi = 100 - (100 / (1 + rs))
            rsi_vals.append(rsi)
        nn = min(30, len(rsi_vals))
        return {"rsi": rsi_vals[-nn:], "dates": [k["date"] for k in kline[-nn:]]}

    @classmethod
    def _boll(cls, kline, n=20, k=2):
        if len(kline) < n:
            return None
        closes = [k["close"] for k in kline]
        mid_v, up_v, lo_v = [], [], []
        for i in range(len(closes)):
            if i < n - 1:
                mid_v.append(None); up_v.append(None); lo_v.append(None)
                continue
            w = closes[i - n + 1:i + 1]
            mid = sum(w) / n
            std = (sum((x - mid) ** 2 for x in w) / n) ** 0.5
            mid_v.append(mid); up_v.append(mid + k * std); lo_v.append(mid - k * std)
        nn = min(30, len(mid_v))
        return {"mid": mid_v[-nn:], "upper": up_v[-nn:], "lower": lo_v[-nn:],
                "dates": [k["date"] for k in kline[-nn:]]}

    @classmethod
    def _wr(cls, kline, n=14):
        if len(kline) < n:
            return None
        wr_vals = []
        for i in range(len(kline)):
            if i < n - 1:
                continue
            window = kline[i - n + 1:i + 1]
            hh, ll = max(w["high"] for w in window), min(w["low"] for w in window)
            close = kline[i]["close"]
            wr = ((hh - close) / (hh - ll)) * -100 if hh > ll else -50
            wr_vals.append(wr)
        nn = min(30, len(wr_vals))
        return {"wr": wr_vals[-nn:], "dates": [k["date"] for k in kline[-nn:]]}
