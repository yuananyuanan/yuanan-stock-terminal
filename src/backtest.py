# -*- coding: utf-8 -*-
"""
次日开盘回测引擎。
每日开盘后自动追踪昨日隔夜池标的的次日表现：
  - 隔夜收益率 = (次日开盘价 - 昨日买入价) / 昨日买入价
  - 跳空缺口 = 同上
  - 全日收益 = (次日收盘价 - 昨日买入价) / 昨日买入价
  - 胜负判定 = 次日开盘价 > 买入价 → win
"""

import threading
from datetime import datetime, timedelta
from database import get_overnight_pool, save_backtest, get_latest_pool_date, get_backtest_stats


class Backtester:
    def __init__(self, fetcher, notifier):
        self.fetcher = fetcher
        self.notifier = notifier

    def run_backtest(self, pool_date=None):
        """对指定日期的隔夜池执行回测。pool_date 为空则取最近一期。"""
        if not pool_date:
            pool_date = get_latest_pool_date()
        if not pool_date:
            self.notifier.log("回测跳过：无隔夜池记录", "DEBUG")
            return 0

        picks = get_overnight_pool(pool_date)
        if not picks:
            self.notifier.log("回测跳过：%s 无隔夜池数据" % pool_date, "DEBUG")
            return 0

        codes = [p["code"] for p in picks]
        rt = self.fetcher.get_realtime(codes)
        today = datetime.now().strftime("%Y-%m-%d")

        # 如果回测日期就是今天，跳过（还没到次日）
        if pool_date == today:
            self.notifier.log("回测跳过：隔夜池日期=今天，尚未到次日", "DEBUG")
            return 0

        count = 0
        for p in picks:
            code = p["code"]
            q = rt.get(code)
            if not q:
                save_backtest(pool_date, code, p.get("name", ""), p.get("buy_price", 0), 0, 0)
                continue
            buy_price = p.get("buy_price", 0) or q.get("prev_close", 0)
            next_open = q.get("open", 0)
            next_close = q.get("price", 0)
            save_backtest(pool_date, code, p.get("name", ""), buy_price, next_open, next_close)
            count += 1

        self.notifier.log("回测完成：%s 隔夜池 %d 只，已追踪 %d 只" % (pool_date, len(picks), count), "INFO")
        return count

    def get_stats(self, days=30):
        """获取回测统计。"""
        return get_backtest_stats(days)

    def should_run(self):
        """判断今日是否需要执行回测（交易日 9:25-9:35 之间执行一次）。"""
        now = datetime.now()
        if now.weekday() >= 5:
            return False
        if not (9 <= now.hour <= 10):
            return False
        latest = get_latest_pool_date()
        if not latest:
            return False
        # 隔夜池日期必须是今天之前
        try:
            pool_dt = datetime.strptime(latest, "%Y-%m-%d")
            if (now - pool_dt).days < 1:
                return False
        except Exception:
            return False
        return True
