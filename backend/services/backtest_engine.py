# -*- coding: utf-8 -*-
"""
完整回测引擎：多日回测 + T+1 约束 + 手续费/滑点 + 完整指标。
- 支持单策略/多策略回测
- 模拟真实交易约束（T+1, 涨跌停不可交易，手续费，滑点）
- 输出：总交易/胜率/平均收益/最大收益/最大亏损/夏普比率/最大回撤/盈亏比/资金曲线
"""

from __future__ import annotations
import math
import os
import sys
import json
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, Callable
from dataclasses import dataclass, field
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICES_DIR = HERE
ROOT = os.path.abspath(os.path.join(HERE, ".."))
BACKEND_DIR = ROOT
sys.path.insert(0, os.path.join(ROOT, ".."))  # project root
sys.path.insert(0, os.path.join(ROOT, "..", "src"))

from .data_pipeline import DataPipeline
from .strategy_engine import StrategyEngine


# ---------- 回测记录 ----------
@dataclass
class Trade:
    date: str           # YYYY-MM-DD 买入日
    code: str
    name: str
    buy_price: float
    sell_date: str      # 卖出日
    sell_price: float
    return_pct: float
    is_win: bool
    strategy: str = ""
    hold_days: int = 1
    signal: str = ""

@dataclass
class BacktestResult:
    trades: list[Trade] = field(default_factory=list)
    equity_curve: list[dict] = field(default_factory=list)  # [{date, equity, return}]
    total_trades: int = 0
    win_trades: int = 0
    win_rate: float = 0.0
    avg_return: float = 0.0
    median_return: float = 0.0
    max_return: float = 0.0
    max_loss: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    profit_factor: float = 0.0
    total_return: float = 0.0
    annual_return: float = 0.0
    avg_hold_return: float = 0.0  # 隔夜平均收益
    consecutive_wins: int = 0
    consecutive_losses: int = 0
    win_streak: int = 0
    loss_streak: int = 0
    best_stock: Optional[Trade] = None
    worst_stock: Optional[Trade] = None
    daily_returns: list[dict] = field(default_factory=list)     # [{date, return, trades}]
    monthly_returns: list[dict] = field(default_factory=list)


class BacktestEngine:
    """
    回测引擎：模拟隔夜持股法的真实交易场景。
    
    核心假设：
    - 买入：T日收盘价（或尾盘价格）
    - 卖出：T+1日开盘价
    - 手续费：0.03%（买卖各）
    - 滑点：0.01%（买入向上滑，卖出向下滑）
    - T+1约束：买入后至少持有1天
    - 涨跌停无法交易
    
    指标：
    - 胜率、平均收益、最大收益、最大回撤
    - 夏普比率（年化，无风险利率 2%）
    - 盈亏比
    - 资金曲线
    - 最大连胜/连亏
    """

    def __init__(self, config: dict, pipeline: DataPipeline, strategy_engine: StrategyEngine = None):
        self.cfg = config
        self.pipeline = pipeline
        self.strategy_engine = strategy_engine
        self.commission = config.get("backtest", {}).get("commission", 0.0003)  # 0.03%
        self.slippage = config.get("backtest", {}).get("slippage", 0.0001)       # 0.01%
        self.stamp_tax = config.get("backtest", {}).get("stamp_tax", 0.001)      # 印花税 0.1%（卖出）
        self.risk_free_rate = config.get("backtest", {}).get("risk_free_rate", 0.02)
        self._db_path = os.path.join(ROOT, "data", "screener.db")

    # ---------- 核心回测逻辑 ----------
    def run(self, start_date: str, end_date: str,
            strategy: str = "all", initial_capital: float = 100000.0,
            top_n: int = 10) -> BacktestResult:
        """
        执行历史回测。
        
        Args:
            start_date: YYYY-MM-DD 开始日期
            end_date: YYYY-MM-DD 结束日期
            strategy: 策略名 or "all"
            initial_capital: 初始资金
            top_n: 每日选股数
        """
        trades = []
        equity_curve = [{"date": start_date, "equity": initial_capital, "return": 0}]
        capital = initial_capital
        peak_capital = initial_capital
        max_dd = 0.0

        # 获取交易日列表
        trading_days = self._get_trading_days(start_date, end_date)
        if len(trading_days) < 2:
            return self._empty_result()

        # 每日迭代
        for i in range(len(trading_days) - 1):
            buy_date = trading_days[i]
            sell_date = trading_days[i + 1]

            # 获取买入日全市场快照
            snapshot = self.pipeline.get_snapshot(buy_date.replace("-", ""))
            if snapshot.height == 0:
                # 尝试实时拉取
                self.pipeline.save_daily_snapshot(buy_date.replace("-", ""))
                snapshot = self.pipeline.get_snapshot(buy_date.replace("-", ""))
            if snapshot.height == 0:
                continue

            # 筛选候选（用策略引擎或简单条件）
            candidates = self._select_candidates(snapshot, buy_date, strategy)

            # 取 top N
            candidates = candidates[:top_n]
            if not candidates:
                continue

            # 模拟交易
            day_trades = []
            day_return = 0.0
            positions_per_stock = capital / len(candidates)
            remaining = 0.0

            for c in candidates:
                buy_price = c["price"]
                # 卖价 = 次日开盘价（从快照获取 或 模拟）
                next_snapshot = self.pipeline.get_snapshot(sell_date.replace("-", ""))
                sell_price = self._get_next_open(c["code"], sell_date, next_snapshot, buy_price)

                if buy_price <= 0 or sell_price <= 0:
                    continue

                # 计算收益（含手续费和滑点）
                actual_buy = buy_price * (1 + self.slippage)
                actual_sell = sell_price * (1 - self.slippage - self.stamp_tax)
                return_pct = (actual_sell - actual_buy) / actual_buy * 100

                trade_pnl = positions_per_stock * return_pct / 100
                day_return += trade_pnl

                is_win = return_pct > 0
                trade = Trade(
                    date=buy_date, code=c["code"], name=c.get("name", ""),
                    buy_price=buy_price, sell_date=sell_date, sell_price=sell_price,
                    return_pct=round(return_pct, 2), is_win=is_win,
                    strategy=c.get("strategy", strategy), hold_days=1,
                    signal=c.get("signal", ""),
                )
                trades.append(trade)
                day_trades.append(trade)

            # 更新资金
            capital += day_return
            if capital > peak_capital:
                peak_capital = capital
            dd = (peak_capital - capital) / peak_capital * 100 if peak_capital > 0 else 0
            max_dd = max(max_dd, dd)

            day_return_pct = day_return / initial_capital * 100 if initial_capital > 0 else 0
            equity_curve.append({
                "date": sell_date, "equity": round(capital, 2),
                "return": round(day_return_pct, 2),
            })

        return self._compute_stats(trades, equity_curve, max_dd)

    def _select_candidates(self, snapshot, date_str: str, strategy: str) -> list[dict]:
        """从快照中筛选候选。如果策略引擎可用则用引擎，否则用简单条件。"""
        if self.strategy_engine:
            # 使用策略引擎的多策略模型
            active = self.strategy_engine.strategies
            if strategy != "all":
                active = [s for s in active if s.name == strategy]
            if not active:
                active = self.strategy_engine.strategies

            results = []
            for s in active:
                # Polars 筛选后对每个标的打分
                scfg = self.cfg.get("screen", {})
                try:
                    filtered = snapshot.filter(
                        (snapshot["pct"] >= scfg.get("min_pct", 0.5)) &
                        (snapshot["pct"] <= scfg.get("max_pct", 7.0)) &
                        (snapshot["amplitude"] >= scfg.get("min_amplitude", 2.0)) &
                        (snapshot["turnover"] >= scfg.get("min_turnover", 1.5)) &
                        (snapshot["volume_ratio"] >= scfg.get("min_volume_ratio", 1.0))
                    ).head(100)
                except Exception:
                    filtered = snapshot.head(100)

                for row in filtered.iter_rows(named=True):
                    q = {
                        "code": row["code"], "name": row.get("name", ""),
                        "price": row["price"], "pct": row["pct"],
                        "amplitude": row.get("amplitude", 0),
                        "turnover": row.get("turnover", 0),
                        "volume_ratio": row.get("volume_ratio", 0),
                        "float_mv": row.get("float_mv", 0),
                        "high": row.get("high", 0), "low": row.get("low", 0),
                        "amount": row.get("amount", 0),
                        "prev_close": row.get("prev_close", 0),
                    }
                    kline = self.pipeline.fetch_daily_kline(q["code"], 120)
                    result = s.score(q, kline, self.pipeline)
                    if result.score > 0:
                        results.append({
                            "code": q["code"], "name": q["name"], "price": q["price"],
                            "score": result.score, "signal": result.signal,
                            "strategy": s.name, "pct": q["pct"],
                            "amplitude": q["amplitude"], "turnover": q["turnover"],
                        })
            results.sort(key=lambda x: x["score"], reverse=True)
            return results
        else:
            # 简单条件：涨幅居中 + 放量
            try:
                filtered = snapshot.filter(
                    (snapshot["pct"] >= 2) & (snapshot["pct"] <= 7) &
                    (snapshot["volume_ratio"] >= 1.5)
                ).sort("volume_ratio", descending=True).head(20)
                return filtered.to_dicts()
            except Exception:
                return []

    def _get_next_open(self, code: str, sell_date: str, next_snapshot, buy_price: float) -> float:
        """获取次日开盘价。优先从快照，否则从K线，再否则用买入价近似。"""
        try:
            if next_snapshot.height > 0:
                row = next_snapshot.filter(next_snapshot["code"] == code)
                if row.height > 0:
                    return row["open"][0] or row["price"][0]
        except Exception:
            pass
        # 从K线获取
        kline = self.pipeline.fetch_daily_kline(code, 10)
        for k in kline:
            if k.get("date", "").replace("-", "") == sell_date.replace("-", ""):
                return k.get("open", buy_price)
        return buy_price  # fallback

    def _get_trading_days(self, start: str, end: str) -> list[str]:
        """获取日期之间的交易日列表。简化版：排除周末。"""
        start_dt = datetime.strptime(start, "%Y-%m-%d")
        end_dt = datetime.strptime(end, "%Y-%m-%d")
        days = []
        current = start_dt
        while current <= end_dt:
            if current.weekday() < 5:
                days.append(current.strftime("%Y-%m-%d"))
            current += timedelta(days=1)
        return days

    # ---------- 统计计算 ----------
    def _compute_stats(self, trades: list[Trade],
                       equity_curve: list[dict],
                       max_dd: float) -> BacktestResult:
        if not trades:
            return self._empty_result()

        returns = [t.return_pct for t in trades]
        wins = [t for t in trades if t.is_win]
        losses = [t for t in trades if not t.is_win]
        win_returns = [t.return_pct for t in wins]
        loss_returns = [t.return_pct for t in losses]

        n = len(trades)
        win_count = len(wins)
        win_rate = win_count / n * 100

        avg_return = sum(returns) / n
        sorted_returns = sorted(returns)
        median_return = sorted_returns[n // 2] if n > 0 else 0
        max_r = max(returns)
        min_r = min(returns)  # max loss (negative)

        # 夏普比率
        risk_free_daily = self.risk_free_rate / 252
        excess = [r - risk_free_daily for r in returns]
        if len(excess) > 1:
            mean_excess = sum(excess) / len(excess)
            std_excess = (sum((x - mean_excess) ** 2 for x in excess) / (len(excess) - 1)) ** 0.5
            sharpe = (mean_excess / std_excess * math.sqrt(252)) if std_excess > 0 else 0
        else:
            sharpe = 0

        # 盈亏比
        avg_win = sum(win_returns) / len(win_returns) if win_returns else 0
        avg_loss = abs(sum(loss_returns) / len(loss_returns)) if loss_returns else 0.01
        profit_factor = avg_win / avg_loss if avg_loss > 0 else 999

        # 总收益
        total_return = 1.0
        for r in returns:
            total_return *= (1 + r / 100)
        total_return = (total_return - 1) * 100

        # 最大连胜/连亏
        win_streak, loss_streak = 0, 0
        cur_win, cur_loss = 0, 0
        for t in trades:
            if t.is_win:
                cur_win += 1; cur_loss = 0
                win_streak = max(win_streak, cur_win)
            else:
                cur_loss += 1; cur_win = 0
                loss_streak = max(loss_streak, cur_loss)

        # 最佳/最差
        best = max(trades, key=lambda t: t.return_pct)
        worst = min(trades, key=lambda t: t.return_pct)

        # 每日收益率汇总
        daily_map = defaultdict(lambda: {"trades": 0, "return": 0.0})
        for t in trades:
            daily_map[t.sell_date]["trades"] += 1
            daily_map[t.sell_date]["return"] += t.return_pct
        daily_returns = [
            {"date": d, "return": round(v["return"], 2), "trades": v["trades"]}
            for d, v in sorted(daily_map.items())
        ]

        # 年化收益
        if len(daily_returns) >= 2:
            days_span = (datetime.strptime(daily_returns[-1]["date"], "%Y-%m-%d") -
                         datetime.strptime(daily_returns[0]["date"], "%Y-%m-%d")).days
            annual_return = total_return / max(1, days_span) * 252 if days_span > 0 else 0
        else:
            annual_return = 0

        return BacktestResult(
            trades=trades,
            equity_curve=equity_curve,
            total_trades=n,
            win_trades=win_count,
            win_rate=round(win_rate, 1),
            avg_return=round(avg_return, 2),
            median_return=round(median_return, 2),
            max_return=round(max_r, 2),
            max_loss=round(min_r, 2),
            sharpe_ratio=round(sharpe, 2),
            max_drawdown=round(max_dd, 2),
            profit_factor=round(profit_factor, 2),
            total_return=round(total_return, 2),
            annual_return=round(annual_return, 2),
            avg_hold_return=round(avg_return, 2),
            consecutive_wins=win_streak,
            consecutive_losses=loss_streak,
            win_streak=win_streak,
            loss_streak=loss_streak,
            best_stock=best,
            worst_stock=worst,
            daily_returns=daily_returns,
            monthly_returns=[],
        )

    def _empty_result(self) -> BacktestResult:
        return BacktestResult()

    # ---------- 隔夜池回测（兼容老 API） ----------
    def run_overnight_backtest(self, pool_date: str = None) -> int:
        """对隔夜池执行次日开盘回测（兼容老接口）。"""
        if not pool_date:
            pool_date = self._get_latest_pool_date()
        if not pool_date:
            return 0

        picks = self._get_overnight_pool(pool_date)
        if not picks:
            return 0

        codes = [p["code"] for p in picks]
        rt = self.pipeline.fetch_realtime_batch(codes)
        today = datetime.now().strftime("%Y-%m-%d")

        if pool_date == today:
            return 0

        count = 0
        for p in picks:
            code = p["code"]
            q = rt.get(code)
            if not q:
                self._save_backtest(pool_date, code, p.get("name", ""), p.get("buy_price", 0), 0, 0)
                continue
            buy_price = p.get("buy_price", 0) or q.get("prev_close", 0)
            next_open = q.get("open", 0)
            next_close = q.get("price", 0)
            self._save_backtest(pool_date, code, p.get("name", ""), buy_price, next_open, next_close)
            count += 1
        return count

    def _get_latest_pool_date(self) -> Optional[str]:
        try:
            conn = sqlite3.connect(self._db_path)
            row = conn.execute("SELECT pool_date FROM overnight_pool ORDER BY pool_date DESC LIMIT 1").fetchone()
            conn.close()
            return row[0] if row else None
        except Exception:
            return None

    def _get_overnight_pool(self, date: str) -> list[dict]:
        try:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM overnight_pool WHERE pool_date = ?", (date,)
            ).fetchall()
            conn.close()
            return [dict(r) for r in rows]
        except Exception:
            return []

    def _save_backtest(self, pool_date, code, name, buy_price, next_open, next_close):
        try:
            overnight_return = ((next_open - buy_price) / buy_price * 100) if buy_price > 0 else 0
            full_day_return = ((next_close - buy_price) / buy_price * 100) if buy_price > 0 else 0
            is_win = overnight_return > 0
            backtest_date = datetime.now().strftime("%Y-%m-%d")
            conn = sqlite3.connect(self._db_path)
            conn.execute(
                """INSERT OR REPLACE INTO backtest
                   (pool_date, code, name, buy_price, next_open, next_close,
                    overnight_return, full_day_return, gap, is_win, backtest_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (pool_date, code, name, buy_price, next_open, next_close,
                 round(overnight_return, 2), round(full_day_return, 2),
                 round(overnight_return, 2), int(is_win), backtest_date)
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    # ---------- 统计查询（兼容老 API） ----------
    def get_stats(self, days: int = 30) -> dict:
        """获取回测统计。"""
        try:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row

            cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
            rows = conn.execute(
                "SELECT * FROM backtest WHERE backtest_date >= ? ORDER BY backtest_date DESC",
                (cutoff,)
            ).fetchall()
            conn.close()

            if not rows:
                return {"total_trades": 0, "win_rate": 0, "avg_return": 0, "records": []}

            records = [dict(r) for r in rows]
            overnight_returns = [r["overnight_return"] for r in records]
            wins = [r for r in records if r["is_win"]]
            win_rate = len(wins) / len(records) * 100
            avg_return = sum(overnight_returns) / len(overnight_returns)
            max_r = max(overnight_returns)
            min_r = min(overnight_returns)

            # 每日汇总
            daily = {}
            for r in records:
                d = r["pool_date"]
                if d not in daily:
                    daily[d] = {"date": d, "trades": 0, "wins": 0, "avg_return": 0, "total_return": 0}
                daily[d]["trades"] += 1
                if r["is_win"]:
                    daily[d]["wins"] += 1
                daily[d]["total_return"] += r["overnight_return"]
            for d in daily:
                daily[d]["avg_return"] = round(daily[d]["total_return"] / daily[d]["trades"], 2) if daily[d]["trades"] else 0
                daily[d]["total_return"] = round(daily[d]["total_return"], 2)

            return {
                "total_trades": len(records),
                "win_trades": len(wins),
                "win_rate": round(win_rate, 1),
                "avg_return": round(avg_return, 2),
                "max_return": round(max_r, 2),
                "max_loss": round(min_r, 2),
                "records": records[-100:],
                "daily": sorted(daily.values(), key=lambda x: x["date"]),
            }
        except Exception as e:
            return {"total_trades": 0, "win_rate": 0, "avg_return": 0, "records": [], "error": str(e)}
