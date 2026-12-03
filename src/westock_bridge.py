# -*- coding: utf-8 -*-
"""
westock-data 桥接模块。
- 通过 npx westock-data-skillhub CLI 获取高精度 1 分钟 K 线
- 回退：无 npx → 返回 [] → screener 用 40 点 OHLC 代理
"""

import subprocess
import json
import os
import time
from datetime import datetime, timedelta

_CACHE = {}
_CACHE_TTL = 300  # 5分钟


def fetch_m1_bars(code, date=None):
    """获取单只股票的 1 分钟 K 线。
    返回 [{t,o,c,h,l,v}] 或 []。
    """
    now = time.time()
    cache_key = "%s_%s" % (code, date or "latest")
    if cache_key in _CACHE and now - _CACHE[cache_key][0] < _CACHE_TTL:
        return _CACHE[cache_key][1]

    try:
        cmd = ["npx", "-y", "westock-data-skillhub@1.0.5",
               "kline", code, "--period", "m1", "--limit", "250", "--raw"]
        if date:
            cmd += ["--start", date, "--end", date]

        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=15,
            env={**os.environ, "NODE_NO_WARNINGS": "1"}
        )
        if result.returncode != 0 or not result.stdout.strip():
            return []

        data = json.loads(result.stdout)
        if not isinstance(data, list) or not data:
            return []

        bars = []
        for b in data:
            dt = b.get("date", "")
            if not dt:
                continue
            bars.append({
                "t": dt.replace("-", "").replace(" ", "").replace(":", "")[:12],
                "o": float(b.get("open", 0)),
                "c": float(b.get("last", b.get("close", 0))),
                "h": float(b.get("high", 0)),
                "l": float(b.get("low", 0)),
                "v": float(b.get("volume", 0)),
            })
        # 反转：API 返回从新到旧，我们只要旧到新（升序）
        bars.reverse()
        _CACHE[cache_key] = (now, bars)
        return bars
    except FileNotFoundError:
        # npx 不可用
        return []
    except Exception:
        return []


def _recent_trading_date():
    """返回最近交易日（YYYY-MM-DD），跳过周末。"""
    d = datetime.now()
    for _ in range(5):
        if d.weekday() < 5:  # Mon-Fri
            return d.strftime("%Y-%m-%d")
        d -= timedelta(days=1)
    return datetime.now().strftime("%Y-%m-%d")
