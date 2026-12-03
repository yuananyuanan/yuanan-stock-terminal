# -*- coding: utf-8 -*-
"""Pydantic 数据模型 —— 全部 API 请求/响应结构体。"""

from __future__ import annotations
from typing import Optional, Any
from pydantic import BaseModel, Field
from datetime import date as DateType


# ---------- 行情 ----------
class RealtimeQuote(BaseModel):
    code: str
    name: str
    price: float = 0.0
    pct: float = 0.0
    change: float = 0.0
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    prev_close: float = 0.0
    amplitude: float = 0.0
    turnover: float = 0.0
    volume_ratio: float = 0.0
    float_mv: float = 0.0
    total_mv: float = 0.0
    amount: float = 0.0
    pe_ttm: float = 0.0
    limit_up: float = 0.0
    limit_down: float = 0.0
    limit_up_pct: float = 0.0

class IndexQuote(BaseModel):
    code: str
    name: str
    price: float = 0.0
    pct: float = 0.0
    change: float = 0.0

class KlineBar(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int = 0
    amount: float = 0.0
    pct: float = 0.0

class IntradayBar(BaseModel):
    t: str
    o: float
    h: float
    l: float
    c: float
    v: int = 0

class IndicatorData(BaseModel):
    dif: list[float] = []
    dea: list[float] = []
    macd: list[float] = []
    k: list[float] = []
    d: list[float] = []
    j: list[float] = []
    rsi: list[float] = []
    upper: list[Optional[float]] = []
    mid: list[Optional[float]] = []
    lower: list[Optional[float]] = []
    wr: list[float] = []
    dates: list[str] = []


# ---------- 选股 ----------
class FactorDetail(BaseModel):
    late_strength: float = 0.0
    pct_fit: float = 0.0
    amplitude_fit: float = 0.0
    volume_expand: float = 0.0
    ma_bull: float = 0.0
    turnover_fit: float = 0.0

class Candidate(BaseModel):
    rank: int = 0
    code: str
    name: str
    price: float
    pct: float
    amplitude: float
    turnover: float = 0.0
    volume_ratio: float = 0.0
    float_mv: float = 0.0
    high: float = 0.0
    low: float = 0.0
    amount: float = 0.0
    industry: str = ""
    score: float = 0.0
    signal: str = "weak"
    ma_values: dict[str, float] = {}
    factors: FactorDetail = FactorDetail()
    reasons: list[str] = []
    market_pct: float = 0.0
    strategy: str = "overnight"
    ma_bull_desc: str = ""
    late_desc: str = ""

class StockDetail(BaseModel):
    code: str
    name: str
    price: float
    pct: float
    prev_close: float = 0.0
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    amplitude: float = 0.0
    turnover: float = 0.0
    volume_ratio: float = 0.0
    float_mv: float = 0.0
    amount: float = 0.0
    limit_up: float = 0.0
    limit_down: float = 0.0
    industry: str = ""
    score: float = 0.0
    signal: str = "weak"
    market_pct: float = 0.0
    passed: bool = True
    fail_reason: str = ""
    ma_values: dict[str, float] = {}
    factors: FactorDetail = FactorDetail()
    reasons: list[str] = []
    kline: list[KlineBar] = []
    intraday: list[IntradayBar] = []
    indicators: Optional[dict] = None


# ---------- 情绪 / 板块 ----------
class SentimentData(BaseModel):
    up_count: int = 0
    down_count: int = 0
    flat_count: int = 0
    limit_up_count: int = 0
    limit_down_count: int = 0
    up_ratio: float = 0.0
    update_time: str = ""

class SectorData(BaseModel):
    code: str
    name: str
    pct: float = 0.0
    lead_stock: str = ""
    lead_pct: float = 0.0
    stock_count: int = 0

class SectorStocks(BaseModel):
    sector_code: str = ""
    sector_name: str = ""
    stocks: list[dict] = []


# ---------- 回测 ----------
class BacktestRecord(BaseModel):
    id: Optional[int] = None
    pool_date: str = ""
    code: str = ""
    name: str = ""
    buy_price: float = 0.0
    next_open: float = 0.0
    next_close: float = 0.0
    overnight_return: float = 0.0
    full_day_return: float = 0.0
    gap: float = 0.0
    is_win: bool = False
    backtest_date: str = ""
    strategy: str = ""

class BacktestStats(BaseModel):
    total_trades: int = 0
    win_trades: int = 0
    win_rate: float = 0.0
    avg_return: float = 0.0
    max_return: float = 0.0
    max_loss: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    profit_factor: float = 0.0
    avg_hold_return: float = 0.0
    daily_returns: list[dict] = []
    best_stocks: list[dict] = []
    worst_stocks: list[dict] = []

class BacktestRequest(BaseModel):
    pool_date: Optional[str] = None
    strategy: str = "all"
    days: int = 90

class BacktestRunRequest(BaseModel):
    start_date: str
    end_date: str
    strategy: str = "all"
    initial_capital: float = 100000.0
    top_n: int = 10


# ---------- 自选 / 隔夜池 ----------
class WatchlistItem(BaseModel):
    code: str
    name: str = ""
    price: float = 0.0
    pct: float = 0.0
    change: float = 0.0
    turnover: float = 0.0
    volume_ratio: float = 0.0
    note: str = ""

class WatchlistAdd(BaseModel):
    code: str
    name: str = ""
    note: str = ""

class OvernightPick(BaseModel):
    code: str
    name: str = ""
    buy_price: float = 0.0
    score: float = 0.0
    signal: str = ""
    screen_date: str = ""
    strategy: str = ""

class OvernightAdd(BaseModel):
    code: str
    date: Optional[str] = None
    note: str = ""


# ---------- 配置 ----------
class StrategyConfig(BaseModel):
    name: str
    description: str = ""
    enabled: bool = True
    params: dict = {}

class WeightsConfig(BaseModel):
    late_strength: float = 30.0
    pct_fit: float = 15.0
    amplitude_fit: float = 12.0
    volume_expand: float = 15.0
    ma_bull: float = 18.0
    turnover_fit: float = 10.0

class ScreenConfig(BaseModel):
    top_n: int = 20
    min_score: float = 0
    min_pct: float = 0.5
    max_pct: float = 7.0
    min_amplitude: float = 2.0
    max_amplitude: float = 9.0
    min_turnover: float = 1.5
    max_turnover: float = 18.0
    min_volume_ratio: float = 1.0
    min_float_mv: float = 30.0
    max_float_mv: float = 1200.0
    late_window_minutes: int = 60
    late_min_rise_bp: int = 20
    market_min_pct: float = -1.5
    exclude_st: bool = True
    exclude_new_stocks_days: int = 60
    exclude_cyb: bool = True
    exclude_kcb: bool = True
    exclude_bj: bool = True
    use_full_market: bool = True


# ---------- 快照 ----------
class SnapshotResponse(BaseModel):
    server_time: str = ""
    phase: str = ""
    phase_label: str = ""
    indices: dict[str, IndexQuote] = {}
    candidates: list[Candidate] = []
    overnight_picks: list[OvernightPick] = []
    overnight_date: str = ""
    last_screen_time: str = ""
    last_screen_tag: str = ""
    selected: Optional[str] = None
    sentiment: SentimentData = SentimentData()
    sectors: list[SectorData] = []
    config: dict = {}
    strategies: list[dict] = []
    logs: list[str] = []

class ConfigUpdateRequest(BaseModel):
    weights: Optional[dict] = None
    screen: Optional[dict] = None
    strategies: Optional[list[dict]] = None
    refresh: Optional[dict] = None
    trading: Optional[dict] = None
    push: Optional[dict] = None
    universe: Optional[dict] = None

class ForceScreenRequest(BaseModel):
    strategy: str = "all"

class StockDetailRequest(BaseModel):
    code: str


# ---------- 策略自定义 ----------
class CustomStrategyInput(BaseModel):
    name: str
    description: str = ""
    conditions: list[dict] = []     # [{factor, operator, value, weight}]
    filters: dict = {}              # {min_pct, max_pct, ...}
    enabled: bool = True


# ---------- AI 注入 ----------
class AIInjectRequest(BaseModel):
    type: str                       # lhb, tdx, tdx_single, industry, industry_single
    code: Optional[str] = None
    payload: dict = {}
