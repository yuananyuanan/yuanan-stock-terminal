"""全市场行情 ETL：baostock -> 本地 DuckDB。

数据来源 baostock（api.baostock.com:17010，本机已验证可用，免费免 token）。
把全市场 A 股的日线 / 5 分钟 K 线落地到 backend/data/market.duckdb，
供策略引擎零网络调用读取。

用法：
  # 初次全量（日线，约 2.5 年，全市场 ~5000 只）
  python backend/scripts/etl_baostock.py --start 2024-01-01

  # 夜盘增量（仅最近 5 个交易日，日线 + 5 分钟）
  python backend/scripts/etl_baostock.py --days 5 --freq daily,5

  # 测试小批量
  python backend/scripts/etl_baostock.py --limit 50 --start 2024-01-01

注意：baostock 的 query_all_stock().get_data() 在 pandas 2.x 下因 df.append
已移除而报错，这里改用 result.data 直接取行，规避该问题。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend.services.market_store import MarketStore, _to_bs_symbol  # noqa: E402


def _log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def get_stock_list(bs) -> list[str]:
    """返回 baostock 代码列表（sh.600000 格式）。

    优先使用应用自带的全市场股票宇宙文件（data/stock_index.json，5438 只），
    它正是选股引擎的筛选标的来源，保证本地库覆盖选股标的。
    回退：baostock query_all_stock（用最近交易日，day='' 不稳定）。
    """
    # 优先：应用股票宇宙文件
    universe = os.path.join(ROOT, "data", "stock_index.json")
    if os.path.exists(universe):
        try:
            with open(universe) as f:
                idx = json.load(f)
            codes = []
            for k in idx.keys():
                # 仅取沪深的 A 股（baostock 不提供北交所 bj 数据；筛选池本就排除北交所）
                if len(k) >= 4 and k[:2] in ("sh", "sz"):
                    codes.append(f"{k[:2]}.{k[2:]}")
            if codes:
                return codes
        except Exception:
            pass
    # 回退：baostock 全市场列表
    day = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")
    rs = bs.query_all_stock(day=day)
    if rs.error_code != "0" or not getattr(rs, "data", None):
        rs = bs.query_all_stock(day="")
    fields = getattr(rs, "fields", None) or []
    rows = getattr(rs, "data", None) or []
    if "code" not in fields:
        return []
    ci = fields.index("code")
    return [row[ci] for row in rows if row and len(row) > ci and row[ci]]


def parse_rows(result, freq: str) -> list[dict]:
    """从历史查询 result.get_data()（DataFrame，pandas2.x 可用）解析标准行。"""
    try:
        df = result.get_data()
    except Exception:
        df = None
    if df is None or len(df) == 0:
        return []
    rows = df.to_dict("records")
    out = []
    if freq == "daily":
        for r in rows:
            try:
                out.append(
                    {
                        "date": r.get("date"),
                        "open": r.get("open"),
                        "high": r.get("high"),
                        "low": r.get("low"),
                        "close": r.get("close"),
                        "volume": r.get("volume"),
                        "amount": r.get("amount", 0),
                        "pct": r.get("pctChg", 0),
                        "preclose": 0.0,
                    }
                )
            except Exception:
                continue
    else:  # 5min
        for r in rows:
            try:
                out.append(
                    {
                        "datetime": str(r.get("time", ""))[:14],
                        "open": r.get("open"),
                        "high": r.get("high"),
                        "low": r.get("low"),
                        "close": r.get("close"),
                        "volume": r.get("volume"),
                        "amount": r.get("amount", 0),
                    }
                )
            except Exception:
                continue
    return out


def run(args):
    import baostock as bs

    store = MarketStore()
    _log(f"本地库: {store.db_path}  当前日线条数={store.daily_count()}")

    lg = bs.login()
    if lg.error_code != "0":
        _log(f"baostock 登录失败: {lg.error_msg}")
        return
    _log("baostock 登录成功")

    codes = get_stock_list(bs)
    _log(f"全市场股票数: {len(codes)}")
    if args.limit:
        codes = codes[: args.limit]
        _log(f"受 --limit 限制，处理前 {len(codes)} 只")

    end = datetime.now().strftime("%Y-%m-%d")
    if args.days:
        start = (datetime.now() - timedelta(days=args.days + 10)).strftime("%Y-%m-%d")
    else:
        start = args.start

    freqs = [f.strip() for f in args.freq.split(",") if f.strip()]
    sleep_s = 0.0 if args.no_sleep else 0.06

    # 断点续传：已覆盖且数据充足的标的跳过（中断后重跑不重复下载）
    covered = set(store.covered_symbols())
    skipped = 0

    ok = fail = 0
    t0 = time.time()
    for i, code in enumerate(codes):
        app_symbol = code.replace(".", "")
        if app_symbol in covered:
            skipped += 1
            continue
        for freq in freqs:
            try:
                if freq == "daily":
                    rs = bs.query_history_k_data_plus(
                        code,
                        "date,open,high,low,close,volume,amount,turn,pctChg",
                        start_date=start,
                        end_date=end,
                        frequency="d",
                        adjustflag="2",
                    )
                    rows = parse_rows(rs, "daily")
                    store.upsert_daily(app_symbol, rows)
                else:
                    rs = bs.query_history_k_data_plus(
                        code,
                        "date,time,open,high,low,close,volume,amount",
                        start_date=start,
                        end_date=end,
                        frequency="5",
                        adjustflag="2",
                    )
                    rows = parse_rows(rs, "5")
                    store.upsert_min5(app_symbol, rows)
                if rows:
                    ok += 1
                else:
                    fail += 1
            except Exception as e:
                fail += 1
                if i < 5:
                    _log(f"  [{code}/{freq}] 异常: {e}")
        if sleep_s:
            time.sleep(sleep_s)
        if (i + 1) % 200 == 0:
            _log(
                f"进度 {i+1}/{len(codes)}  日线条数={store.daily_count()}  "
                f"已跳过={skipped}  ok={ok} fail={fail}  用时={time.time()-t0:.0f}s"
            )

    bs.logout()
    _log(
        f"完成。日线条数={store.daily_count()}  最新日期={store.latest_date()}  "
        f"覆盖股票={len(store.covered_symbols())}  总用时={time.time()-t0:.0f}s"
    )
    store.close()


def main():
    p = argparse.ArgumentParser(description="baostock -> DuckDB 全市场 ETL")
    p.add_argument("--start", default="2024-01-01", help="初始全量起始日")
    p.add_argument("--days", type=int, default=0, help="增量模式：仅拉最近 N 个交易日")
    p.add_argument("--freq", default="daily", help="逗号分隔: daily,5")
    p.add_argument("--limit", type=int, default=0, help="仅处理前 N 只（测试）")
    p.add_argument("--no-sleep", action="store_true", help="不限流（快但易被限）")
    args = p.parse_args()
    run(args)


if __name__ == "__main__":
    main()
