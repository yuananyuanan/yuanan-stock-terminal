# -*- coding: utf-8 -*-
"""
FastAPI 后端主入口 —— 替代 http.server，提供：
- SSE 实时推送
- 异步 API 端点
- OpenAPI 自动文档
- 策略引擎 + 回测引擎 + 数据管道
"""

from __future__ import annotations
import os
import sys
import json
import copy
import threading
import asyncio
import time
import importlib
from datetime import datetime, timedelta
from typing import Optional
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
WEB_DIR = os.path.join(ROOT, "web")
FRONTEND_DIST = os.path.join(ROOT, "frontend", "dist")
sys.path.insert(0, os.path.join(ROOT, "src"))

# 导入老配置模块
try:
    from config import load_config, save_config, _deep_merge
except ImportError:
    def load_config():
        with open(os.path.join(ROOT, "config.json")) as f:
            return json.load(f)
    def save_config(cfg):
        with open(os.path.join(ROOT, "config.json"), "w") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    def _deep_merge(base, override):
        for k, v in override.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                _deep_merge(base[k], v)
            else:
                base[k] = v
        return base

if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from services.data_pipeline import DataPipeline
from services.strategy_engine import StrategyEngine
from services.backtest_engine import BacktestEngine

from services.data_pipeline import DataPipeline
from services.strategy_engine import StrategyEngine
from services.backtest_engine import BacktestEngine
from services.news_pipeline import get_topics, get_topic

# 导入老 Fetcher 作为数据回退（在 cfg 加载之后）
class AppState:
    def __init__(self):
        self.lock = threading.Lock()
        self.phase = "closed"
        self.phase_label = "休市"
        self.server_time = ""
        self.indices: dict = {}
        self.candidates: list = []
        self.overnight_picks: list = []
        self.overnight_date = ""
        self.last_screen_time = ""
        self.last_screen_tag = ""
        self.selected: Optional[str] = None
        self.sentiment: dict = {}
        self.sectors: list = []
        self.logs: list[str] = []
        self._sse_clients: list[asyncio.Queue] = []

    def log(self, msg: str, level: str = "INFO"):
        ts = datetime.now().strftime("%H:%M:%S")
        entry = f"[{ts}] [{level}] {msg}"
        self.logs.append(entry)
        if len(self.logs) > 200:
            self.logs = self.logs[-200:]
        # 推送 SSE
        for q in self._sse_clients:
            try:
                q.put_nowait(entry)
            except Exception:
                pass

    def add_sse_client(self, q: asyncio.Queue):
        self._sse_clients.append(q)

    def remove_sse_client(self, q: asyncio.Queue):
        if q in self._sse_clients:
            self._sse_clients.remove(q)


state = AppState()
cfg = load_config()
pipeline = DataPipeline(cfg)
strategy_engine = StrategyEngine(cfg, pipeline)
backtest_engine = BacktestEngine(cfg, pipeline, strategy_engine)

# 初始化老 Fetcher（在 cfg 加载之后，用于数据回退）
_old_fetcher = None
_src_dir = os.path.join(ROOT, "src")
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)
try:
    import fetcher as _fetcher_mod
    _old_fetcher = _fetcher_mod.Fetcher(cfg)
except Exception:
    pass

# ---------- 调度器 ----------
def _get_phase() -> tuple[str, str]:
    """判断当前交易时段。"""
    now = datetime.now()
    if now.weekday() >= 5:
        return "closed", "周末休市"
    h, m = now.hour, now.minute
    t = h * 60 + m
    if t < 9 * 60 + 15:
        return "pre", "盘前"
    elif t < 11 * 60 + 30:
        return "morning", "早盘"
    elif t < 13 * 60:
        return "lunch", "午休"
    elif t < 15 * 60 + 5:
        return "afternoon", "午盘"
    elif t < 15 * 60 + 30:
        return "post", "盘后"
    return "closed", "收盘"

async def _scheduler_loop():
    """后台调度循环（错误不会导致服务崩溃）。"""
    while True:
        try:
            phase, label = _get_phase()
            state.phase = phase
            state.phase_label = label
            state.server_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # 更新指数
            try:
                state.indices = pipeline.fetch_indices()
            except Exception:
                pass

            # 选股：所有时段允许
            if not state.candidates:
                await _do_screen()

            # 盘后执行隔夜选股
            if phase == "post" and not state.overnight_date:
                await _do_overnight_screen()

            # 盘中刷新频率高，休市低
            if phase in ("morning", "afternoon"):
                await asyncio.sleep(5)
            elif phase == "pre":
                await asyncio.sleep(30)
            else:
                await asyncio.sleep(600)  # 休市10分钟刷新一次
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[scheduler] error: {e}")
            await asyncio.sleep(10)

def _is_trading_now() -> bool:
    """当前是否处于 A股交易时段 (周一~周五 9:30-11:30 / 13:00-15:00)。"""
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.hour * 60 + now.minute
    return (9 * 60 + 30 <= t <= 11 * 60 + 30) or (13 * 60 <= t <= 15 * 60)


def _load_universe() -> list[str]:
    """全市场代码列表：优先 fetcher 全市场(需 EastMoney)，失败/不全则回退静态 stock_index.json (覆盖全市场 ~5000 只)。"""
    try:
        codes = _old_fetcher.get_stock_list() if _old_fetcher else []
        if codes and len(codes) >= 200:
            return [c for c, _ in codes] if isinstance(codes[0], tuple) else list(codes)
    except Exception:
        pass
    # 回退：静态索引 (5438 只, 全市场)
    try:
        fp = os.path.join(ROOT, "data", "stock_index.json")
        with open(fp) as f:
            idx = json.load(f)
        u = cfg["universe"]
        inc_kcb = u.get("include_kcb", False)
        inc_bj = u.get("include_bj", False)
        ex_st = u.get("exclude_st", True)
        out = []
        for code, v in idx.items():
            if not code.startswith(("sh", "sz", "bj")):
                continue
            name = v.get("_n", "") if isinstance(v, dict) else str(v)
            if code.startswith("bj") and not inc_bj:
                continue
            if code.startswith("sh688") and not inc_kcb:
                continue
            if ex_st and "ST" in name.upper():
                continue
            out.append(code)
        if out:
            return out
    except Exception as e:
        print(f"[universe] stock_index.json 加载失败: {e}")
    # 最后兜底
    try:
        return [c for c, _ in (_old_fetcher.get_stock_list() if _old_fetcher else [])]
    except Exception:
        return []


async def _do_screen(strategy_filter: str = "all"):
    """执行选股（全市场扫描，全部在后台线程执行，避免阻塞事件循环）。"""
    import asyncio
    loop = asyncio.get_event_loop()
    try:
        def _screen_all():
            # 获取全市场代码列表 (EastMoney 不可用时回退到静态 stock_index.json 覆盖全市场)
            codes = _load_universe()
            if not codes:
                return [], {}
            is_closed = not _is_trading_now()
            return strategy_engine.screen(codes, strategy_filter=strategy_filter, is_closed=is_closed)
        merged, by_strategy = await loop.run_in_executor(None, _screen_all)
        with state.lock:
            state.candidates = merged
            state.last_screen_time = datetime.now().strftime("%H:%M:%S")
            state.last_screen_tag = "auto"
        state.log(f"自动选股完成: {len(merged)} 只候选", "INFO") if merged else state.log("选股结果为空", "WARN")
    except Exception as e:
        state.log(f"选股失败: {e}", "ERROR")

async def _do_overnight_screen():
    """盘后执行隔夜选股落盘。"""
    try:
        codes = _load_universe()
        if not codes:
            return
        merged, _ = strategy_engine.screen(codes, "overnight")
        with state.lock:
            state.overnight_picks = merged[:20]
            state.overnight_date = datetime.now().strftime("%Y-%m-%d")
        # 保存到数据库
        # db.save_overnight_pool(state.overnight_date, state.overnight_picks)
        state.log(f"隔夜选股完成: {len(state.overnight_picks)} 只", "INFO")
    except Exception as e:
        state.log(f"隔夜选股失败: {e}", "ERROR")


# ---------- FastAPI 应用 ----------
@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio
    state.log("FastAPI 服务启动", "INFO")
    task = asyncio.create_task(_scheduler_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

app = FastAPI(title="隔夜持股法 - 智能选股看板", version="2.0")

# 后台数据预热（启动时异步执行，不阻塞）
@app.on_event("startup")
async def startup_event():
    import asyncio
    # 初始化数据库表（确保 trade_history 等表存在）
    try:
        import src.database as _db
        _db.init_db()
    except Exception:
        pass
    async def _warm():
        try:
            loop = asyncio.get_event_loop()
            def _idx():
                if _old_fetcher:
                    return _old_fetcher.get_indices()
                return pipeline.fetch_indices()
            state.indices = await loop.run_in_executor(None, _idx)
            state.server_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        except Exception as e:
            print(f"[startup] warm failed: {e}")
    # 后台加载行业映射（避免首次请求卡顿）
    async def _load_ind():
        try:
            if _old_fetcher:
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(None, _old_fetcher._load_industry_bulk)
                _old_fetcher._ind_loaded = True
                print("[startup] industry map loaded", flush=True)
        except Exception as e:
            print(f"[startup] industry load failed: {e}", flush=True)
    asyncio.create_task(_warm())
    asyncio.create_task(_load_ind())
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


# ---------- 静态文件（默认老 HTML，新版 React 在 /v2） ----------
@app.get("/", response_model=None)
@app.get("/index.html", response_model=None)
async def serve_index():
    # 默认使用老版网页（用户熟悉的界面）
    fp = os.path.join(WEB_DIR, "index.html")
    if os.path.exists(fp):
        return FileResponse(fp, media_type="text/html; charset=utf-8")
    # 回退到新 React 前端
    if os.path.exists(os.path.join(FRONTEND_DIST, "index.html")):
        return FileResponse(os.path.join(FRONTEND_DIST, "index.html"), media_type="text/html; charset=utf-8")
    return JSONResponse({"error": "index.html not found"}, status_code=404)

# 新版 React 前端（访问 /v2）
@app.get("/v2", response_model=None)
async def serve_react():
    fp = os.path.join(FRONTEND_DIST, "index.html")
    if os.path.exists(fp):
        return FileResponse(fp, media_type="text/html; charset=utf-8")
    return JSONResponse({"error": "新前端未构建，请先运行 npm run build"}, status_code=404)

# 新版 React 前端静态资源
if os.path.exists(FRONTEND_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")

# 老版静态文件兼容
if os.path.exists(WEB_DIR):
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


# ---------- SSE 实时推送 ----------
@app.get("/api/events")
async def sse_events():
    q: asyncio.Queue = asyncio.Queue()
    state.add_sse_client(q)

    async def generate():
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=30)
                    yield f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            state.remove_sse_client(q)

    return StreamingResponse(generate(), media_type="text/event-stream")


# ---------- 快照 API ----------
@app.get("/api/snapshot")
async def get_snapshot():
    with state.lock:
        snap = {
            "server_time": state.server_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "phase": state.phase or "closed",
            "phase_label": state.phase_label or "休市",
            "indices": state.indices,
            "candidates": state.candidates,
            "overnight_picks": state.overnight_picks,
            "overnight_date": state.overnight_date,
            "last_screen_time": state.last_screen_time,
            "last_screen_tag": state.last_screen_tag,
            "selected": state.selected,
            "sentiment": state.sentiment,
            "sectors": state.sectors,
            "strategies": strategy_engine.list_strategies(),
            "logs": state.logs[-50:],
        }
    return snap

async def _fetch_sentiment():
    """在后台线程中获取市场情绪（避免阻塞事件循环）。"""
    import asyncio
    loop = asyncio.get_event_loop()
    try:
        def _do():
            from src.fetcher import Fetcher
            return Fetcher(cfg).get_market_sentiment()
        return await loop.run_in_executor(None, _do)
    except Exception:
        return {"up_count": 0, "down_count": 0}

async def _fetch_sectors():
    """在后台线程中获取板块数据（避免阻塞事件循环）。"""
    import asyncio
    loop = asyncio.get_event_loop()
    try:
        def _do():
            from src.fetcher import Fetcher
            return Fetcher(cfg).get_sectors()
        return await loop.run_in_executor(None, _do)
    except Exception:
        return []


# ---------- 个股详情 API ----------
@app.get("/api/stock/{code}")
async def stock_detail(code: str):
    loop = asyncio.get_event_loop()
    def _do():
        detail = strategy_engine.analyze_single(code, old_fetcher=_old_fetcher)
        if not detail:
            raise HTTPException(404, f"无数据: {code}")
        return detail
    try:
        return await loop.run_in_executor(None, _do)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


# ---------- 指数详情 API ----------
@app.get("/api/index/{code}")
async def index_detail(code: str):
    """获取指数详情：K线 + 资金流向。"""
    loop = asyncio.get_event_loop()
    def _do():
        kline = pipeline.fetch_index_kline(code, 60)
        fund_flow = pipeline.fetch_index_fund_flow(code)
        # 从 indices 缓存中取实时行情
        quote = state.indices.get(code, {})
        return {
            "code": code,
            "name": quote.get("name", ""),
            "price": quote.get("price", 0),
            "pct": quote.get("pct", 0),
            "change": quote.get("change", 0),
            "kline": kline,
            "fund_flow": fund_flow,
        }
    try:
        return await loop.run_in_executor(None, _do)
    except Exception as e:
        raise HTTPException(500, str(e))


# ---------- 选股 API ----------
@app.post("/api/inject_candidates")
async def inject_candidates(data: list[dict]):
    """MCP/外部数据源注入候选池。"""
    with state.lock:
        state.candidates = data
        state.last_screen_time = datetime.now().strftime("%H:%M:%S")
        state.last_screen_tag = "mcp"
    state.log(f"MCP注入候选池: {len(data)} 只", "INFO")
    return {"ok": True, "count": len(data)}

@app.post("/api/force_screen")
async def force_screen(strategy: str = "all"):
    await _do_screen(strategy)
    return {"ok": True, "count": len(state.candidates), "message": "" if state.candidates else "当前行情数据不可用"}


# ---------- 本地行情库 ETL ----------
@app.post("/api/etl")
async def trigger_etl(data: dict = {}):
    """后台触发 baostock -> DuckDB 全市场 ETL。"""
    import threading
    from types import SimpleNamespace
    def _bg():
        try:
            sys.path.insert(0, ROOT)
            from backend.scripts.etl_baostock import run as etl_run
            args = SimpleNamespace(
                start=data.get("start", "2024-01-01"),
                days=data.get("days", 0),
                freq=data.get("freq", "daily"),
                limit=data.get("limit", 0),
                no_sleep=bool(data.get("no_sleep", False)),
            )
            etl_run(args)
        except Exception as e:
            state.log(f"ETL 失败: {e}", "ERROR")
    threading.Thread(target=_bg, daemon=True).start()
    return {"ok": True, "message": "ETL 任务已提交（后台运行）"}


@app.get("/api/etl/status")
async def etl_status():
    """本地行情库覆盖统计。"""
    try:
        from backend.services.market_store import MarketStore
        s = MarketStore()
        return {
            "ok": True,
            "daily_count": s.daily_count(),
            "latest_date": s.latest_date(),
            "covered_symbols": len(s.covered_symbols()),
            "db_path": s.db_path,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/select")
async def select_stock(data: dict):
    code = data.get("code")
    with state.lock:
        state.selected = code
    return {"ok": True, "selected": code}


# ---------- 策略管理 API ----------
@app.get("/api/strategies")
async def list_strategies():
    return strategy_engine.list_strategies()

@app.post("/api/strategies/custom")
async def add_custom_strategy(data: dict):
    custom = strategy_engine.add_custom_strategy(data)
    if custom:
        return {"ok": True, "strategy": custom.to_dict()}
    raise HTTPException(400, "无法创建策略：条件无效")

@app.delete("/api/strategies/{name}")
async def remove_strategy(name: str):
    ok = strategy_engine.remove_strategy(name)
    if ok:
        return {"ok": True}
    raise HTTPException(400, "无法删除内置策略")


# ---------- 回测 API ----------
@app.get("/api/backtest")
async def get_backtest(days: int = Query(30)):
    return backtest_engine.get_stats(days)

@app.post("/api/backtest/run")
async def run_backtest(data: dict):
    start_date = data.get("start_date", (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d"))
    end_date = data.get("end_date", datetime.now().strftime("%Y-%m-%d"))
    strategy = data.get("strategy", "all")
    initial_capital = data.get("initial_capital", 100000)
    top_n = data.get("top_n", 10)

    result = backtest_engine.run(start_date, end_date, strategy, initial_capital, top_n)
    return {
        "total_trades": result.total_trades,
        "win_rate": result.win_rate,
        "avg_return": result.avg_return,
        "max_return": result.max_return,
        "max_loss": result.max_loss,
        "sharpe_ratio": result.sharpe_ratio,
        "max_drawdown": result.max_drawdown,
        "profit_factor": result.profit_factor,
        "total_return": result.total_return,
        "annual_return": result.annual_return,
        "win_streak": result.win_streak,
        "loss_streak": result.loss_streak,
        "trades": [
            {
                "date": t.date, "code": t.code, "name": t.name,
                "buy_price": t.buy_price, "sell_date": t.sell_date,
                "sell_price": t.sell_price, "return_pct": t.return_pct,
                "is_win": t.is_win, "strategy": t.strategy, "signal": t.signal,
            }
            for t in result.trades[-50:]
        ],
        "equity_curve": result.equity_curve[-60:],
        "daily_returns": result.daily_returns[-30:],
        "ok": True,
    }

@app.post("/api/backtest/run_overnight")
async def run_overnight_backtest(data: dict = None):
    if not data:
        data = {}
    pool_date = data.get("date")
    count = backtest_engine.run_overnight_backtest(pool_date)
    return {"ok": True, "count": count}


# ---------- 自选股 API ----------
@app.get("/api/watchlist")
async def get_watchlist():
    try:
        import src.database as db
        wl = db.get_watchlist()
        if wl:
            codes = [w["code"] for w in wl]
            # 用老 Fetcher 获取实时行情（数据解析准确）
            if _old_fetcher:
                rt = _old_fetcher.get_realtime(codes)
            else:
                rt = pipeline.fetch_realtime_batch(codes)
            for w in wl:
                q = rt.get(w["code"], {})
                w["price"] = q.get("price", 0) or 0
                w["pct"] = q.get("pct", 0) or 0
                w["change"] = q.get("change", 0) or 0
                w["turnover"] = q.get("turnover", 0) or 0
                w["volume_ratio"] = q.get("volume_ratio", 0) or 0
                w["amount"] = q.get("amount", 0) or 0
                if not w.get("name"):
                    w["name"] = q.get("name", w["code"])
        return wl or []
    except Exception:
        return []

@app.post("/api/watchlist/add")
async def add_watchlist(data: dict):
    code = data.get("code", "")
    name = data.get("name", "")
    note = data.get("note", "")
    if not code:
        raise HTTPException(400, "code required")
    try:
        import src.database as db
        db.add_watch(code, name, note)
        return {"ok": True}
    except Exception as e:
        raise HTTPException(500, str(e))

@app.post("/api/watchlist/remove")
async def remove_watchlist(data: dict):
    code = data.get("code", "")
    if not code:
        raise HTTPException(400, "code required")
    try:
        import src.database as db
        db.remove_watch(code)
        return {"ok": True}
    except Exception as e:
        raise HTTPException(500, str(e))


# ---------- 配置 API ----------
@app.get("/api/config")
async def get_config():
    c = copy.deepcopy(cfg)
    p = c.get("push", {})
    if isinstance(p.get("email"), dict):
        p["email"]["password"] = "******" if p["email"].get("password") else ""
    if p.get("webhook_url"):
        p["webhook_url"] = p["webhook_url"][:20] + "****"
    return c

@app.post("/api/config")
async def update_config(data: dict):
    global cfg
    try:
        cfg = _deep_merge(cfg, data)
        save_config(cfg)
        # 更新引擎配置
        pipeline.cfg = cfg
        strategy_engine.cfg = cfg
        strategy_engine._init_strategies()
        state.log("配置已更新", "INFO")
        return {"ok": True}
    except Exception as e:
        raise HTTPException(500, str(e))


# ---------- 搜索 API ----------
@app.get("/api/search")
async def search_stocks(q: str = Query("")):
    if not q or len(q) < 1:
        return []
    kw = q.strip().lower()
    matched = []
    try:
        if _old_fetcher:
            idx = _old_fetcher.get_industry_index(allow_network=True)
            for code, val in idx.items():
                if len(matched) >= 20:
                    break
                # 提取名称和拼音
                if isinstance(val, dict):
                    name = val.get('_n', code)
                    pinyin = (val.get('_p', '') or '').lower()
                else:
                    name = str(val) if val else code
                    pinyin = ''
                clean_code = code.replace('sh', '').replace('sz', '')
                match = (kw in code.lower() or kw in clean_code or
                         kw in name.lower() or
                         (pinyin and kw in pinyin))
                if match:
                    # 市场标识
                    mkt = '沪' if code.startswith('sh') or clean_code.startswith(('6','9')) else '深'
                    if clean_code.startswith('688'): mkt = '科创'
                    elif clean_code.startswith('300'): mkt = '创业'
                    matched.append({"code": code, "name": name, "market": mkt})
    except Exception as e:
        print(f"[search] error: {e}", flush=True)
        pass
    return matched[:20]


# ---------- 日志 API ----------
@app.get("/api/logs")
async def get_logs():
    return {"logs": state.logs[-100:]}


# ---------- 当前持仓 API ----------
@app.get("/api/holdings")
async def get_holdings():
    import asyncio, sqlite3
    loop = asyncio.get_event_loop()
    def _do():
        try:
            conn = sqlite3.connect(os.path.join(ROOT, "data", "screener.db"))
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM holdings ORDER BY buy_date DESC").fetchall()
            conn.close()
            holdings = [dict(r) for r in rows]
            if holdings and _old_fetcher:
                codes = [h["code"] for h in holdings]
                rt = _old_fetcher.get_realtime(codes)
                for h in holdings:
                    q = rt.get(h["code"], {})
                    h["current_price"] = q.get("price", 0) or 0
                    h["pct"] = q.get("pct", 0) or 0
                    bp = h.get("buy_price", 0) or 0
                    cp = h.get("current_price", 0) or 0
                    h["profit"] = round((cp - bp) * h.get("shares", 0), 2)
                    h["profit_pct"] = round((cp / bp - 1) * 100, 2) if bp > 0 else 0
                    h["can_sell"] = h.get("buy_date", "") != datetime.now().strftime("%Y-%m-%d")
            return holdings
        except Exception as e:
            print(f"[holdings] error: {e}")
            return []
    return await loop.run_in_executor(None, _do)

@app.post("/api/holdings/buy")
async def buy_stock(data: dict):
    import sqlite3
    code = data.get("code", "")
    name = data.get("name", "")
    price = float(data.get("price", 0))
    shares = int(data.get("shares", 100))
    if not code or price <= 0:
        raise HTTPException(400, "code and price required")
    if shares % 100 != 0:
        raise HTTPException(400, "A股每手100股，请输入100的整数倍")
    try:
        conn = sqlite3.connect(os.path.join(ROOT, "data", "screener.db"))
        today = datetime.now().strftime("%Y-%m-%d")
        cost = round(price * shares, 2)
        # 检查是否已持有
        existing = conn.execute("SELECT shares, cost FROM holdings WHERE code = ?", (code,)).fetchone()
        if existing:
            new_shares = existing[0] + shares
            new_cost = round(existing[1] + cost, 2)
            conn.execute("UPDATE holdings SET shares=?, cost=?, buy_price=?, buy_date=? WHERE code=?",
                         (new_shares, new_cost, price, today, code))
        else:
            conn.execute("INSERT INTO holdings (code, name, buy_price, buy_date, shares, cost) VALUES (?,?,?,?,?,?)",
                         (code, name, price, today, shares, cost))
        conn.commit()
        conn.close()
        # 记录交易历史
        try:
            import src.database as _db
            _db.add_trade(code, name, "buy", price, shares)
        except Exception:
            pass
        return {"ok": True, "code": code, "shares": existing[0] + shares if existing else shares}
    except Exception as e:
        raise HTTPException(500, str(e))

@app.post("/api/holdings/sell")
async def sell_stock(data: dict):
    import sqlite3
    code = data.get("code", "")
    shares = int(data.get("shares", 0))
    price = float(data.get("price", 0))
    if not code or shares <= 0:
        raise HTTPException(400, "code and shares required")
    try:
        conn = sqlite3.connect(os.path.join(ROOT, "data", "screener.db"))
        h = conn.execute("SELECT * FROM holdings WHERE code = ?", (code,)).fetchone()
        if not h:
            raise HTTPException(400, "未持有该股票")
        # T+1检查
        if h[4] == datetime.now().strftime("%Y-%m-%d"):
            raise HTTPException(400, "T+1规则：今日买入的股票需次日方可卖出")
        if shares > h[5]:
            raise HTTPException(400, f"可卖数量不足，当前持有 {h[5]} 股")
        remaining = h[5] - shares
        if remaining <= 0:
            conn.execute("DELETE FROM holdings WHERE code = ?", (code,))
        else:
            new_cost = round(h[6] * (remaining / h[5]), 2)
            conn.execute("UPDATE holdings SET shares=?, cost=? WHERE code=?", (remaining, new_cost, code))
        conn.commit()
        conn.close()
        # 记录交易历史
        try:
            import src.database as _db
            _db.add_trade(code, h[2] or code, "sell", price or h[3], shares)
        except Exception:
            pass
        return {"ok": True, "code": code, "remaining": remaining}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/api/holdings/history")
async def trade_history(limit: int = Query(200)):
    """获取历史交易记录。"""
    import asyncio
    loop = asyncio.get_event_loop()
    def _do():
        try:
            import src.database as db
            return db.get_trade_history(limit)
        except Exception as e:
            print(f"[history] error: {e}")
            return []
    return await loop.run_in_executor(None, _do)


# ---------- 其他兼容端点 ----------
@app.get("/api/sentiment")
async def sentiment():
    import asyncio
    loop = asyncio.get_event_loop()
    try:
        def _do():
            from src.fetcher import Fetcher
            return Fetcher(cfg).get_market_sentiment()
        return await loop.run_in_executor(None, _do)
    except Exception:
        return {"up_count": 0, "down_count": 0}

@app.get("/api/sectors")
async def sectors():
    import asyncio
    loop = asyncio.get_event_loop()
    try:
        def _do():
            from src.fetcher import Fetcher
            return Fetcher(cfg).get_sectors()
        return await loop.run_in_executor(None, _do)
    except Exception:
        return []

@app.get("/api/news/topics")
async def news_topics(date: Optional[str] = Query(None)):
    try:
        return get_topics(date)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/news/topic/{tid}")
async def news_topic(tid: str):
    t = get_topic(tid)
    if not t:
        raise HTTPException(status_code=404, detail="topic not found")
    return t


@app.get("/api/news/sync")
async def news_sync(date: Optional[str] = Query(None), num: int = Query(100)):
    """立即从真实财经新闻源（新浪滚动）拉取并聚类落盘，刷新资讯题材星链数据。"""
    import asyncio, sys
    from pathlib import Path
    from datetime import date as _date
    scripts_dir = Path(__file__).resolve().parent / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        import sync_news  # 延迟导入，避免影响启动
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"load sync_news failed: {e}")
    d = date or _date.today().strftime("%Y-%m-%d")
    loop = asyncio.get_event_loop()
    try:
        res = await loop.run_in_executor(None, lambda: sync_news.sync(d, num))
        return {"ok": True, "sync": res}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/news/topic_stocks")
async def news_topic_stocks(topic: str = Query(...), limit: int = Query(12)):
    """资讯题材 → 相关 A 股个股（基于后端行业映射，需本机已加载行业分类）"""
    import sys as _sys
    scripts_dir = os.path.join(ROOT, "backend", "scripts")
    if scripts_dir not in _sys.path:
        _sys.path.insert(0, scripts_dir)
    try:
        import topic_stocks as _ts
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"load topic_stocks failed: {e}")
    ind_map = _old_fetcher._INDUSTRY_MAP if _old_fetcher else {}
    name_map = _load_stock_index()
    stocks = _ts.topic_to_stocks(ind_map, name_map, topic, limit)
    return {"topic": topic, "count": len(stocks), "stocks": stocks}


_STOCK_INDEX_CACHE: dict | None = None


def _load_stock_index() -> dict:
    global _STOCK_INDEX_CACHE
    if _STOCK_INDEX_CACHE is None:
        try:
            with open(os.path.join(ROOT, "data", "stock_index.json"), encoding="utf-8") as f:
                _STOCK_INDEX_CACHE = json.load(f)
        except Exception:
            _STOCK_INDEX_CACHE = {}
    return _STOCK_INDEX_CACHE


@app.get("/api/export")
async def export_data(fmt: str = Query("csv")):
    with state.lock:
        candidates = list(state.candidates)
    if not candidates:
        return {"error": "no data"}
    if fmt == "json":
        return candidates
    import csv, io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["排名", "名称", "代码", "现价", "涨跌幅%", "振幅%", "换手%", "量比", "流通市值(亿)", "评分", "信号", "策略", "触发条件", "触发时间", "行业"])
    for i, c in enumerate(candidates):
        w.writerow([i + 1, c.get("name", ""), c.get("code", ""),
                     c.get("price", 0), round(c.get("pct", 0), 2),
                     round(c.get("amplitude", 0), 2), round(c.get("turnover", 0), 2),
                     round(c.get("volume_ratio", 0), 2), round(c.get("float_mv", 0), 0),
                     round(c.get("score", 0), 1), c.get("signal", ""), c.get("strategy", ""),
                     c.get("trigger_condition", ""), c.get("trigger_time", ""), c.get("industry", "")])
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"candidates_{ts}.csv"
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8-sig")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# ---------- 数据管道 API ----------
@app.get("/api/data/dates")
async def list_data_dates():
    return pipeline.list_available_dates()

@app.post("/api/data/sync")
async def sync_daily_data(date: str = None):
    ok = pipeline.save_daily_snapshot(date)
    return {"ok": ok}


# ---------- 首页（兼容老 HTML） ----------
@app.get("/api/history")
async def get_history(days: int = Query(30)):
    try:
        import src.database as db
        return db.get_history(days)
    except Exception:
        return []

@app.get("/api/overnight_pool")
async def overnight_pool(date: str = Query(None)):
    try:
        import src.database as db
        return db.get_overnight_pool(date)
    except Exception:
        return []

@app.get("/api/overnight_pool/dates")
async def overnight_dates():
    try:
        import src.database as db
        return db.get_overnight_dates()
    except Exception:
        return []

@app.get("/api/signal_accuracy")
async def signal_accuracy(days: int = Query(90)):
    try:
        import src.database as db
        return db.get_signal_accuracy(days)
    except Exception:
        return {}


# ---------- 启动 ----------
def main():
    import uvicorn
    host = cfg.get("server", {}).get("host", "0.0.0.0")
    port = cfg.get("server", {}).get("port", 18888)
    state.log(f"看板服务启动: http://{host}:{port}")
    print(f"隔夜持股看板 v2 已启动 -> http://localhost:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")

if __name__ == "__main__":
    main()
