# -*- coding: utf-8 -*-
"""
SQLite 持久化层：选股历史 / 隔夜池 / 回测记录 / 自选股。
零第三方依赖，仅标准库 sqlite3。
"""

import os
import json
import sqlite3
import threading
from datetime import datetime, date

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.path.join(ROOT, "data", "screener.db")

_lock = threading.Lock()


def _get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = _get_conn()
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS picks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        screen_date TEXT NOT NULL,
        screen_time TEXT NOT NULL,
        tag TEXT,
        code TEXT NOT NULL,
        name TEXT,
        price REAL,
        pct REAL,
        amplitude REAL,
        turnover REAL,
        volume_ratio REAL,
        float_mv REAL,
        score REAL,
        factors TEXT,
        reasons TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_picks_date ON picks(screen_date);
    CREATE INDEX IF NOT EXISTS idx_picks_code ON picks(code);

    CREATE TABLE IF NOT EXISTS overnight_pool (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pool_date TEXT NOT NULL,
        code TEXT NOT NULL,
        name TEXT,
        buy_price REAL,
        score REAL,
        rank INTEGER,
        factors TEXT,
        reasons TEXT,
        UNIQUE(pool_date, code)
    );
    CREATE INDEX IF NOT EXISTS idx_op_date ON overnight_pool(pool_date);

    CREATE TABLE IF NOT EXISTS backtest (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pool_date TEXT NOT NULL,
        code TEXT NOT NULL,
        name TEXT,
        buy_price REAL,
        next_open REAL,
        next_close REAL,
        overnight_return REAL,
        gap_pct REAL,
        day_return REAL,
        status TEXT,
        created_at TEXT,
        UNIQUE(pool_date, code)
    );
    CREATE INDEX IF NOT EXISTS idx_bt_date ON backtest(pool_date);

    CREATE TABLE IF NOT EXISTS watchlist (
        code TEXT PRIMARY KEY,
        name TEXT,
        added_at TEXT,
        note TEXT
    );

    CREATE TABLE IF NOT EXISTS config_snapshot (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        saved_at TEXT,
        config TEXT
    );

    CREATE TABLE IF NOT EXISTS trade_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT NOT NULL,
        name TEXT,
        action TEXT NOT NULL,
        price REAL,
        shares INTEGER,
        amount REAL,
        date TEXT,
        timestamp TEXT DEFAULT (datetime('now'))
    );
    """)
    conn.commit()
    conn.close()


def save_picks(screen_date, screen_time, tag, results):
    conn = _get_conn()
    c = conn.cursor()
    for r in results:
        c.execute(
            "INSERT INTO picks (screen_date, screen_time, tag, code, name, price, pct, "
            "amplitude, turnover, volume_ratio, float_mv, score, factors, reasons) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (screen_date, screen_time, tag, r["code"], r["name"], r.get("price", 0),
             r.get("pct", 0), r.get("amplitude", 0), r.get("turnover", 0),
             r.get("volume_ratio", 0), r.get("float_mv", 0), r.get("score", 0),
             json.dumps(r.get("factors", {}), ensure_ascii=False),
             json.dumps(r.get("reasons", []), ensure_ascii=False))
        )
    conn.commit()
    conn.close()


def save_overnight_pool(pool_date, picks):
    conn = _get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM overnight_pool WHERE pool_date=?", (pool_date,))
    for i, r in enumerate(picks):
        c.execute(
            "INSERT OR REPLACE INTO overnight_pool "
            "(pool_date, code, name, buy_price, score, rank, factors, reasons) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (pool_date, r["code"], r["name"], r.get("price", 0),
             r.get("score", 0), i + 1,
             json.dumps(r.get("factors", {}), ensure_ascii=False),
             json.dumps(r.get("reasons", []), ensure_ascii=False))
        )
    conn.commit()
    conn.close()


def get_overnight_pool(pool_date=None):
    conn = _get_conn()
    if pool_date:
        rows = conn.execute("SELECT * FROM overnight_pool WHERE pool_date=? ORDER BY rank", (pool_date,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM overnight_pool ORDER BY pool_date DESC, rank LIMIT 50").fetchall()
    result = [dict(r) for r in rows]
    conn.close()
    return result


def get_latest_pool_date():
    conn = _get_conn()
    row = conn.execute("SELECT MAX(pool_date) as d FROM overnight_pool").fetchone()
    conn.close()
    return row["d"] if row else None


def save_backtest(pool_date, code, name, buy_price, next_open, next_close):
    overnight_ret = ((next_open - buy_price) / buy_price * 100) if buy_price else 0
    gap_pct = ((next_open - buy_price) / buy_price * 100) if buy_price else 0
    day_ret = ((next_close - buy_price) / buy_price * 100) if buy_price else 0
    if next_open <= 0:
        status = "no_data"
    elif next_open > buy_price:
        status = "win"
    else:
        status = "loss"
    conn = _get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT OR REPLACE INTO backtest "
        "(pool_date, code, name, buy_price, next_open, next_close, "
        "overnight_return, gap_pct, day_return, status, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (pool_date, code, name, buy_price, next_open, next_close,
         round(overnight_ret, 2), round(gap_pct, 2), round(day_ret, 2),
         status, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    )
    conn.commit()
    conn.close()


def get_backtest_stats(days=30):
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM backtest WHERE pool_date >= date('now', ?) ORDER BY pool_date DESC",
        ("-%d days" % days,)
    ).fetchall()
    results = [dict(r) for r in rows]
    conn.close()
    total = len(results)
    wins = len([r for r in results if r["status"] == "win"])
    losses = len([r for r in results if r["status"] == "loss"])
    valid = [r for r in results if r["status"] != "no_data"]
    avg_ret = sum(r["overnight_return"] for r in valid) / max(1, len(valid))
    avg_day = sum(r["day_return"] for r in valid) / max(1, len(valid))

    # 进阶统计
    max_ret = max((r["overnight_return"] for r in valid), default=0)
    min_ret = min((r["overnight_return"] for r in valid), default=0)
    max_day = max((r["day_return"] for r in valid), default=0)
    min_day = min((r["day_return"] for r in valid), default=0)

    # 连胜/连亏统计（按日期排序）
    by_date = {}
    for r in results:
        d = r["pool_date"]
        if d not in by_date:
            by_date[d] = {"date": d, "total": 0, "wins": 0, "losses": 0, "returns": [], "stocks": []}
        by_date[d]["total"] += 1
        if r["status"] == "win":
            by_date[d]["wins"] += 1
        elif r["status"] == "loss":
            by_date[d]["losses"] += 1
        if r["status"] != "no_data":
            by_date[d]["returns"].append(r["overnight_return"])
            by_date[d]["stocks"].append({"code": r["code"], "name": r["name"],
                                         "ret": r["overnight_return"], "day_ret": r["day_return"]})

    daily = []
    max_win_streak = 0
    max_loss_streak = 0
    cur_streak = 0
    for d in sorted(by_date.keys()):
        v = by_date[d]
        avg_r = sum(v["returns"]) / len(v["returns"]) if v["returns"] else 0
        is_win_day = v["wins"] > v["losses"]
        if is_win_day:
            cur_streak = max(0, cur_streak) + 1
        else:
            cur_streak = min(0, cur_streak) - 1
        max_win_streak = max(max_win_streak, cur_streak) if cur_streak > 0 else max_win_streak
        max_loss_streak = max(max_loss_streak, -cur_streak) if cur_streak < 0 else max_loss_streak
        daily.append({"date": d, "total": v["total"], "wins": v["wins"], "losses": v["losses"],
                       "win_rate": round(v["wins"] / v["total"] * 100, 1) if v["total"] else 0,
                       "avg_return": round(avg_r, 2),
                       "stocks": sorted(v["stocks"], key=lambda x: x["ret"], reverse=True)[:5]})

    # 标的级统计：找出表现最好/最差的标的
    stock_stats = {}
    for r in valid:
        c = r["code"]
        if c not in stock_stats:
            stock_stats[c] = {"code": c, "name": r["name"], "count": 0, "wins": 0, "total_ret": 0}
        stock_stats[c]["count"] += 1
        if r["status"] == "win":
            stock_stats[c]["wins"] += 1
        stock_stats[c]["total_ret"] += r["overnight_return"]
    top_stocks = sorted(stock_stats.values(), key=lambda x: x["total_ret"] / x["count"], reverse=True)[:10]

    return {
        "total": total, "wins": wins, "losses": losses,
        "win_rate": round(wins / total * 100, 1) if total else 0,
        "avg_overnight_return": round(avg_ret, 2),
        "avg_day_return": round(avg_day, 2),
        "max_overnight_return": round(max_ret, 2),
        "min_overnight_return": round(min_ret, 2),
        "max_day_return": round(max_day, 2),
        "min_day_return": round(min_day, 2),
        "max_win_streak": max_win_streak,
        "max_loss_streak": max_loss_streak,
        "daily": daily,
        "top_stocks": [{"code": s["code"], "name": s["name"], "count": s["count"],
                         "win_rate": round(s["wins"] / s["count"] * 100, 1),
                         "avg_ret": round(s["total_ret"] / s["count"], 2)} for s in top_stocks],
        "records": results[:100],
    }


def get_signal_accuracy(days=90):
    """计算各信号等级的隔夜回测准确率。
    信号从 overnight_pool.score 推导：>=75 strong_buy, >=60 buy, >=45 watch, <45 weak。
    返回各信号的胜率、平均收益、样本量。
    """
    conn = _get_conn()
    rows = conn.execute("""
        SELECT op.score, bt.status, bt.overnight_return, bt.day_return
        FROM overnight_pool op
        INNER JOIN backtest bt ON op.code = bt.code AND op.pool_date = bt.pool_date
        WHERE op.pool_date >= date('now', ?)
    """, ("-%d days" % days,)).fetchall()
    conn.close()

    def sig_from_score(s):
        if s >= 75: return "strong_buy"
        if s >= 60: return "buy"
        if s >= 45: return "watch"
        return "weak"

    sig_label_cn = {"strong_buy": "强买", "buy": "买入", "watch": "观察", "weak": "弱势"}

    stats = {}
    for r in rows:
        sig = sig_from_score(r["score"] or 0)
        if sig not in stats:
            stats[sig] = {"signal": sig, "label": sig_label_cn.get(sig, sig),
                          "total": 0, "wins": 0, "losses": 0,
                          "avg_return": 0, "avg_day_return": 0, "returns": []}
        s = stats[sig]
        s["total"] += 1
        if r["status"] == "win":
            s["wins"] += 1
        elif r["status"] == "loss":
            s["losses"] += 1
        s["returns"].append(r["overnight_return"] or 0)

    result = []
    for sig in ["strong_buy", "buy", "watch", "weak"]:
        if sig not in stats:
            result.append({"signal": sig, "label": sig_label_cn.get(sig, sig),
                           "total": 0, "wins": 0, "losses": 0,
                           "win_rate": 0, "avg_return": 0, "avg_day_return": 0})
            continue
        s = stats[sig]
        valid = s["wins"] + s["losses"]
        s["win_rate"] = round(s["wins"] / max(1, valid) * 100, 1)
        s["avg_return"] = round(sum(s["returns"]) / max(1, len(s["returns"])), 2)
        del s["returns"]  # don't send raw data
        result.append(s)

    return result


def seed_default_watchlist(codes):
    """从配置导入默认自选股（仅当 watchlist 表为空时）。"""
    conn = _get_conn()
    count = conn.execute("SELECT COUNT(*) as c FROM watchlist").fetchone()
    if count and count["c"] > 0:
        conn.close()
        return
    for code in codes:
        conn.execute(
            "INSERT OR IGNORE INTO watchlist (code, name, added_at, note) VALUES (?,?,?,?)",
            (code, "", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "default")
        )
    conn.commit()
    conn.close()


def get_overnight_pool_history(days=30):
    """获取隔夜池历史记录，按日期分组。"""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM overnight_pool WHERE pool_date >= date('now', ?) "
        "ORDER BY pool_date DESC, rank",
        ("-%d days" % days,)
    ).fetchall()
    results = [dict(r) for r in rows]
    conn.close()
    by_date = {}
    for r in results:
        d = r["pool_date"]
        if d not in by_date:
            by_date[d] = {"date": d, "count": 0, "picks": [], "avg_score": 0}
        by_date[d]["count"] += 1
        by_date[d]["picks"].append({
            "code": r["code"], "name": r["name"],
            "buy_price": r["buy_price"], "score": r["score"], "rank": r["rank"],
        })
        by_date[d]["avg_score"] += r["score"]
    for d in by_date:
        by_date[d]["avg_score"] = round(by_date[d]["avg_score"] / by_date[d]["count"], 1) if by_date[d]["count"] else 0
    return sorted(by_date.values(), key=lambda x: x["date"], reverse=True)


def get_history(days=30):
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM picks WHERE screen_date >= date('now', ?) "
        "ORDER BY screen_date DESC, score DESC LIMIT 500",
        ("-%d days" % days,)
    ).fetchall()
    results = []
    for r in rows:
        d = dict(r)
        d["factors"] = json.loads(d.get("factors") or "{}")
        d["reasons"] = json.loads(d.get("reasons") or "[]")
        results.append(d)
    conn.close()
    return results


# ---- 隔夜池手动管理 ----
def add_overnight_manual(code, date=None, note=""):
    """用户手动添加股票到隔夜池。date 为持仓日期，默认为今天。"""
    conn = _get_conn()
    d = date or datetime.now().strftime("%Y-%m-%d")
    conn.execute(
        "INSERT OR REPLACE INTO overnight_pool (pool_date, code, name, buy_price, score, rank, factors, reasons) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (d, code, note or code, 0, 0, 0, "{}", "[]")
    )
    conn.commit()
    conn.close()


def remove_overnight_manual(code, date=None):
    """删除手动添加的隔夜池条目。"""
    conn = _get_conn()
    d = date or datetime.now().strftime("%Y-%m-%d")
    conn.execute("DELETE FROM overnight_pool WHERE pool_date=? AND code=?", (d, code))
    conn.commit()
    conn.close()


def get_overnight_dates():
    """返回所有有隔夜池数据的日期（倒序）。"""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT DISTINCT pool_date FROM overnight_pool ORDER BY pool_date DESC LIMIT 60"
    ).fetchall()
    conn.close()
    return [r["pool_date"] for r in rows]


# ---- 自选股 ----
def add_watch(code, name="", note=""):
    conn = _get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO watchlist (code, name, added_at, note) VALUES (?,?,?,?)",
        (code, name, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), note)
    )
    conn.commit()
    conn.close()


def remove_watch(code):
    conn = _get_conn()
    conn.execute("DELETE FROM watchlist WHERE code=?", (code,))
    conn.commit()
    conn.close()


def get_watchlist():
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM watchlist ORDER BY added_at DESC").fetchall()
    result = [dict(r) for r in rows]
    conn.close()
    return result


# ---------- 交易历史 ----------
def add_trade(code, name, action, price, shares):
    """记录一笔交易到历史表。action: 'buy' | 'sell'"""
    conn = _get_conn()
    amount = round(price * shares, 2)
    date = datetime.now().strftime("%Y-%m-%d")
    conn.execute(
        "INSERT INTO trade_history (code, name, action, price, shares, amount, date) VALUES (?,?,?,?,?,?,?)",
        (code, name, action, price, shares, amount, date)
    )
    conn.commit()
    conn.close()


def get_trade_history(limit=200):
    """获取交易历史记录，按时间倒序。"""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM trade_history ORDER BY timestamp DESC LIMIT ?", (limit,)
    ).fetchall()
    result = [dict(r) for r in rows]
    conn.close()
    return result
