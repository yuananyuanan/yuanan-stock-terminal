# -*- coding: utf-8 -*-
"""
通达信数据提供模块（桥接模式）。
- 定义 TDX 行情增强数据的数据结构和解析逻辑
- 数据由 AI 侧通过 tdx-connector MCP 获取后注入
- 服务器从共享缓存读取，前端通过 API 透明访问
"""

import json
import time
import threading
from collections import OrderedDict

# 共享缓存（线程安全）
_LOCK = threading.Lock()
_CACHE = {}       # code -> {data, ts}
_CACHE_TTL = 15   # 秒


def inject_quote(code, raw_tdx_data):
    """由 AI 侧调用：注入通达信行情数据。
    raw_tdx_data: tdx_quotes() 的完整返回 JSON（已解析为 dict）
    返回解析后的结构化数据。
    """
    parsed = _parse_tdx(raw_tdx_data)
    with _LOCK:
        _CACHE[code] = {"data": parsed, "ts": time.time()}
    return parsed


def get_quote(code):
    """从缓存读取增强行情。返回 dict 或 None（缓存过期/无数据）。"""
    with _LOCK:
        entry = _CACHE.get(code)
        if entry and time.time() - entry["ts"] < _CACHE_TTL:
            return entry["data"]
    return None


def batch_inject(codes_data):
    """批量注入：{code: tdx_response_dict}。
    内部调用 _parse_tdx 解析每个。
    返回 {code: parsed_dict}。
    """
    results = {}
    with _LOCK:
        for code, raw in codes_data.items():
            parsed = _parse_tdx(raw)
            _CACHE[code] = {"data": parsed, "ts": time.time()}
            results[code] = parsed
    return results


def _parse_tdx(raw):
    """解析通达信 tdx_quotes 返回的数据为结构化指标。"""
    hq = raw.get("HQInfo", {}) or {}
    ext = raw.get("ExtInfo", {}) or {}
    cw = raw.get("CwInfo", {}) or {}
    base = raw.get("BaseInfo", {}) or {}
    pro = raw.get("ProInfo", {}) or {}

    # --- 估值指标 ---
    pe_ttm = pro.get("PETTM") or cw.get("SYL") or 0
    pe_static = pro.get("PEStatic") or 0
    pb = None
    if ext.get("ZSZ") and cw.get("JZC"):
        try:
            pb = round(float(ext["ZSZ"]) / float(cw["JZC"]), 2)
        except Exception:
            pass
    market_cap = ext.get("ZSZ", 0)  # 总市值(元)

    # --- 盈利能力 ---
    eps = cw.get("MGSY2") or ext.get("MGSY") or 0  # 每股收益
    bvps = cw.get("MGJZC2") or ext.get("MGJZC") or 0  # 每股净资产
    roe = None
    if eps and bvps:
        try:
            roe = round(float(eps) / float(bvps) * 100, 2)
        except Exception:
            pass
    revenue = cw.get("YYSR", 0)      # 营业收入(万)
    net_profit = cw.get("JLY", 0)    # 净利润(万)

    # --- 行业 ---
    hy_code = ext.get("BelongHY", "") or cw.get("BelongHY", "")
    hy_more = cw.get("MoreHy", "")

    # --- 风险指标 ---
    alpha = pro.get("Delta", 0)
    beta = pro.get("Gamma", 1)
    implied_vol = pro.get("Implied", 0)

    # --- 阶段表现 ---
    chg_5d = pro.get("Implied", 0)    # 5日涨幅(ProInfo.Implied字段在通达信中表示5日)
    chg_20d = pro.get("Zaf20", 0)     # 20日涨幅
    chg_ytd = pro.get("ThisYear", 0)  # 年内涨幅
    # 注意：通达信中 ProInfo 字段映射需根据实际验证
    chg_10d = pro.get("Theta", 0)     # 10日 (Theta字段在通达信行情中映射为10日)

    # --- 涨停跌停 ---
    zt_price = ext.get("ZTPrice", 0)
    dt_price = ext.get("DTPrice", 0)

    # --- 股本 ---
    total_shares = ext.get("ZGB", 0)      # 总股本(万)
    float_shares = ext.get("LTGB", 0)     # 流通股本(万)
    free_float = ext.get("FreeLtgb", 0)   # 自由流通股(万)

    # --- 股东 ---
    shareholder_count = cw.get("GDRS", 0)  # 股东人数

    # --- 52周 ---
    # TDX 不直接提供52周，可从K线计算，这里留空

    return {
        "pe_ttm": round(float(pe_ttm), 2) if pe_ttm else None,
        "pe_static": round(float(pe_static), 2) if pe_static else None,
        "pb": pb,
        "eps": round(float(eps), 2) if eps else None,
        "bvps": round(float(bvps), 2) if bvps else None,
        "roe": roe,
        "revenue_wan": revenue,
        "net_profit_wan": net_profit,
        "market_cap": market_cap,
        "total_shares_wan": total_shares,
        "float_shares_wan": float_shares,
        "free_float_wan": free_float,
        "shareholder_count": shareholder_count,
        "hy_code": hy_code,
        "hy_more": hy_more,
        "alpha": round(float(alpha), 4) if alpha else None,
        "beta": round(float(beta), 4) if beta else None,
        "implied_volatility": round(float(implied_vol), 2) if implied_vol else None,
        "chg_5d_pct": round(float(chg_5d), 2) if chg_5d else None,
        "chg_10d_pct": round(float(chg_10d), 2) if chg_10d else None,
        "chg_20d_pct": round(float(chg_20d), 2) if chg_20d else None,
        "chg_ytd_pct": round(float(chg_ytd), 2) if chg_ytd else None,
        "zt_price": round(float(zt_price), 2) if zt_price else None,
        "dt_price": round(float(dt_price), 2) if dt_price else None,
        "name": base.get("Name", ""),
    }
