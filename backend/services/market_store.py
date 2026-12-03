"""本地行情数据库（DuckDB 单文件）。

把全市场日线/分钟 K 线落地到本地，供策略引擎在筛选时零网络调用读取。
数据来源：baostock（夜盘 ETL，见 backend/scripts/etl_baostock.py）。

设计要点：
- 单文件 DuckDB（data/market.duckdb），pandas 原生、OLAP 查询快。
- daily 表主键 (symbol, date)，支持 UPSERT 增量更新。
- 读取接口返回与 data_pipeline.fetch_daily_kline 相同字段形状
  （date/open/high/low/close/volume/amount/pct），方便引擎直接替换。
"""
from __future__ import annotations

import os
from typing import Optional

import duckdb

_HERE = os.path.dirname(os.path.abspath(__file__))
# backend/services -> backend -> 隔夜持股(项目根)
ROOT = os.path.dirname(os.path.dirname(_HERE))
DB_DIR = os.path.join(ROOT, "data")
DB_PATH = os.path.join(DB_DIR, "market.duckdb")

# 应用内 symbol 格式: sh600000 / sz000001
# baostock 格式: sh.600000 / sz.000001


def _to_app_symbol(bs_code: str) -> str:
    return bs_code.replace(".", "")


def _to_bs_symbol(app_code: str) -> str:
    # sh600000 -> sh.600000 ; sz000001 -> sz.000001
    if app_code.startswith("sh"):
        return "sh." + app_code[2:]
    if app_code.startswith("sz"):
        return "sz." + app_code[2:]
    return app_code


class MarketStore:
    def __init__(self, db_path: str = DB_PATH, read_only: bool = False):
        os.makedirs(DB_DIR, exist_ok=True)
        self.db_path = db_path
        self.read_only = read_only
        # 只读连接可与 ETL 的写锁并存，避免全市场下载期间读取冲突
        self._conn = duckdb.connect(db_path, read_only=read_only) if read_only else duckdb.connect(db_path)
        if not read_only:
            self._ensure_schema()

    def _ensure_schema(self):
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily (
                symbol  VARCHAR,
                date    VARCHAR,
                open    DOUBLE,
                high    DOUBLE,
                low     DOUBLE,
                close   DOUBLE,
                volume  DOUBLE,
                amount  DOUBLE,
                pct     DOUBLE,
                preclose DOUBLE,
                PRIMARY KEY (symbol, date)
            );
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS min5 (
                symbol  VARCHAR,
                datetime VARCHAR,
                open    DOUBLE,
                high    DOUBLE,
                low     DOUBLE,
                close   DOUBLE,
                volume  DOUBLE,
                amount  DOUBLE,
                PRIMARY KEY (symbol, datetime)
            );
            """
        )

    # ---------- 写入 ----------
    def upsert_daily(self, symbol: str, rows: list[dict]):
        """rows: [{date,open,high,low,close,volume,amount,pct,preclose}]"""
        if not rows:
            return
        data = [
            (
                symbol,
                r.get("date"),
                _f(r.get("open")),
                _f(r.get("high")),
                _f(r.get("low")),
                _f(r.get("close")),
                _f(r.get("volume")),
                _f(r.get("amount")),
                _f(r.get("pct")),
                _f(r.get("preclose")),
            )
            for r in rows
        ]
        self._conn.executemany(
            "INSERT OR REPLACE INTO daily VALUES (?,?,?,?,?,?,?,?,?,?)", data
        )

    def upsert_min5(self, symbol: str, rows: list[dict]):
        if not rows:
            return
        data = [
            (
                symbol,
                r.get("datetime"),
                _f(r.get("open")),
                _f(r.get("high")),
                _f(r.get("low")),
                _f(r.get("close")),
                _f(r.get("volume")),
                _f(r.get("amount")),
            )
            for r in rows
        ]
        self._conn.executemany(
            "INSERT OR REPLACE INTO min5 VALUES (?,?,?,?,?,?,?,?)", data
        )

    # ---------- 读取 ----------
    def get_daily(self, symbol: str, count: int = 250) -> list[dict]:
        """返回 count 根日线（按 date 升序，与 fetch_daily_kline 形状一致）。"""
        rows = self._conn.execute(
            "SELECT date,open,high,low,close,volume,amount,pct,preclose "
            "FROM daily WHERE symbol=? ORDER BY date DESC LIMIT ?",
            [symbol, count],
        ).fetchall()
        rows.reverse()
        return [
            {
                "date": r[0],
                "open": r[1],
                "high": r[2],
                "low": r[3],
                "close": r[4],
                "volume": r[5],
                "amount": r[6],
                "pct": r[7] or 0.0,
                "preclose": r[8] or 0.0,
            }
            for r in rows
        ]

    def get_daily_batch(self, symbols: list[str], count: int = 250) -> dict[str, list[dict]]:
        if not symbols:
            return {}
        placeholders = ",".join(["?"] * len(symbols))
        rows = self._conn.execute(
            f"SELECT symbol,date,open,high,low,close,volume,amount,pct,preclose "
            f"FROM daily WHERE symbol IN ({placeholders}) ORDER BY symbol, date DESC",
            symbols,
        ).fetchall()
        out: dict[str, list] = {s: [] for s in symbols}
        for r in rows:
            out.setdefault(r[0], []).append(
                {
                    "date": r[1],
                    "open": r[2],
                    "high": r[3],
                    "low": r[4],
                    "close": r[5],
                    "volume": r[6],
                    "amount": r[7],
                    "pct": r[8] or 0.0,
                    "preclose": r[9] or 0.0,
                }
            )
        for s in out:
            out[s].reverse()
        return out

    def get_min5(self, symbol: str, count: int = 240) -> list[dict]:
        rows = self._conn.execute(
            "SELECT datetime,open,high,low,close,volume,amount "
            "FROM min5 WHERE symbol=? ORDER BY datetime DESC LIMIT ?",
            [symbol, count],
        ).fetchall()
        rows.reverse()
        return [
            {
                "datetime": r[0],
                "open": r[1],
                "high": r[2],
                "low": r[3],
                "close": r[4],
                "volume": r[5],
                "amount": r[6],
            }
            for r in rows
        ]

    # ---------- 元信息 ----------
    def daily_count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM daily").fetchone()[0]

    def latest_date(self) -> Optional[str]:
        r = self._conn.execute("SELECT MAX(date) FROM daily").fetchone()
        return r[0] if r else None

    def covered_symbols(self) -> set[str]:
        rows = self._conn.execute("SELECT DISTINCT symbol FROM daily").fetchall()
        return {r[0] for r in rows}

    def close(self):
        try:
            self._conn.close()
        except Exception:
            pass


def _f(v):
    try:
        if v is None or v == "":
            return 0.0
        return float(v)
    except Exception:
        return 0.0


# 进程内单例（避免重复打开连接）
_store = None


def get_store() -> MarketStore:
    global _store
    if _store is None:
        _store = MarketStore()
    return _store
