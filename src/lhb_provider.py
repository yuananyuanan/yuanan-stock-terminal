# -*- coding: utf-8 -*-
"""
龙虎榜数据桥接模块。
- 定义龙虎榜数据结构与解析逻辑
- 数据由 AI 侧通过 westock-mcp data_lhb 获取后注入
- 服务器从缓存读取，前端通过 /api/lhb 访问
"""

import json
import time
import threading

_LOCK = threading.Lock()
_CACHE = None        # {"data": parsed, "date": "YYYY-MM-DD", "ts": timestamp}
_CACHE_TTL = 300     # 5分钟（龙虎榜每天变化一次）


def inject_lhb(raw_data):
    """由 AI 侧调用：注入完整龙虎榜数据。
    raw_data: westock-mcp data_lhb 的返回结果
    返回解析后的结构化数据。
    """
    parsed = _parse_lhb(raw_data)
    with _LOCK:
        global _CACHE
        _CACHE = {"data": parsed, "date": raw_data.get("date", ""), "ts": time.time()}
    return parsed


def get_lhb():
    """获取缓存的龙虎榜数据。返回 dict 或 None。"""
    with _LOCK:
        if _CACHE and time.time() - _CACHE["ts"] < _CACHE_TTL:
            return _CACHE["data"]
    return None


def get_lhb_cross(candidate_codes):
    """交叉参考：返回候选池中上了龙虎榜的个股。
    candidate_codes: list[str] 如 ['sh600519','sz000001']
    返回 {code: lhb_entry}
    """
    lhb = get_lhb()
    if not lhb:
        return {}
    cross = {}
    all_stocks = lhb.get("stocks", [])
    # 构建代码索引
    code_map = {s["code"]: s for s in all_stocks if s.get("code")}
    for c in candidate_codes:
        if c in code_map:
            cross[c] = code_map[c]
    return cross


def _parse_lhb(raw):
    """解析 westock data_lhb 返回数据。"""
    result = {
        "date": raw.get("date", ""),
        "overview": _make_overview(raw),
        "stocks": _merge_stocks(raw),
        "hot_money": _parse_hot_money(raw),
        "top_branches": _parse_top_branches(raw),
    }
    return result


def _make_overview(raw):
    """龙虎榜概览统计。"""
    jg = raw.get("jg", []) or []
    yzb = raw.get("yzb", []) or []
    gslmr = raw.get("gslmr", []) or []

    total_institution_buy = sum(s.get("instBuyAmt", 0) or 0 for s in jg)
    total_net_buy = sum(s.get("netBuyAmt", 0) or 0 for s in jg)

    hot_buy = sum(1 for s in jg if (s.get("netBuyRate", 0) or 0) > 10)
    hot_sell = sum(1 for s in jg if (s.get("netBuyRate", 0) or 0) < -10)

    hot_money_net = {h.get("name", ""): h.get("netAmt", 0) or 0 for h in yzb}
    top_hot = sorted(hot_money_net.items(), key=lambda x: abs(x[1]), reverse=True)[:10]

    return {
        "total_institution_buy": total_institution_buy,
        "total_net_buy": total_net_buy,
        "stock_count": len(jg),
        "hot_buy_count": hot_buy,
        "hot_sell_count": hot_sell,
        "top_hot_money": [{"name": n, "net_amt": a} for n, a in top_hot],
        "yzb_count": len(yzb),
    }


def _merge_stocks(raw):
    """合并机构/个股排行数据为统一股票列表。"""
    jg = raw.get("jg", []) or []
    stocks = []

    # 从 jg 构建主要列表
    for s in jg:
        entry = {
            "code": s.get("code", ""),
            "name": s.get("name", ""),
            "td_days": s.get("tdDays", 0),
            "inst_buy_branch_count": s.get("instBuyBranchCount", 0),
            "inst_buy_amt": s.get("instBuyAmt", 0) or 0,
            "inst_buy_rate": s.get("instBuyRate", 0) or 0,
            "total_buy_amt": s.get("totalBuyAmt", 0) or 0,
            "net_buy_amt": s.get("netBuyAmt", 0) or 0,
            "net_buy_rate": s.get("netBuyRate", 0) or 0,
            "rank": s.get("rank", 0),
        }
        # 补充游资标签
        entry["hot_money"] = _find_hot_money(raw, entry["code"])
        stocks.append(entry)

    stocks.sort(key=lambda x: abs(x["net_buy_amt"]), reverse=True)
    return stocks


def _parse_hot_money(raw):
    """解析游资动向。"""
    yzb = raw.get("yzb", []) or []
    result = []
    for h in yzb:
        buys = [b.get("name","") for b in (h.get("buyStock",[]) or [])]
        sells = [s.get("name","") for s in (h.get("sellStock",[]) or [])]
        result.append({
            "name": h.get("name", ""),
            "net_amt": h.get("netAmt", 0) or 0,
            "buy_stocks": buys,
            "sell_stocks": sells,
        })
    return sorted(result, key=lambda x: x["net_amt"], reverse=True)


def _parse_top_branches(raw):
    """营业部TOP榜。"""
    yyb = raw.get("yyb", []) or []
    result = []
    for y in yyb[:20]:
        codes = (y.get("code", "") or "").split(";")
        names = (y.get("stockName", "") or "").split(";")
        stocks = [{"code": c, "name": n} for c, n in zip(codes, names) if c]
        result.append({
            "id": y.get("id", ""),
            "name": y.get("name", ""),
            "buy_amt": y.get("buyAmt", 0) or 0,
            "stocks": stocks,
        })
    return sorted(result, key=lambda x: abs(x["buy_amt"]), reverse=True)


def _find_hot_money(raw, code):
    """查找某只股票关联的游资。"""
    yzb = raw.get("yzb", []) or []
    result = []
    for h in yzb:
        buys = [b.get("code", "") for b in (h.get("buyStock", []) or [])]
        sells = [s.get("code", "") for s in (h.get("sellStock", []) or [])]
        action = ""
        if code in buys:
            action = "buy"
        if code in sells:
            action = "sell" if action else "sell"
        if action:
            result.append({"name": h.get("name", ""), "action": action, "net_amt": h.get("netAmt", 0) or 0})
    return result
