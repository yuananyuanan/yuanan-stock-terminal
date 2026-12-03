# -*- coding: utf-8 -*-
"""
行业分类桥接模块（东方财富 MX）。
- 7种行业分类体系：申万2021/东财2016/证监会2012/中信2020/中证2021/GICS/国民经济2017
- 数据由 AI 侧通过 mx-ds-mcp mx_ashare_finance_data 获取后批量注入
- 服务器通过 /api/industry/{code} 提供查询
"""

import json
import time
import threading

_LOCK = threading.Lock()
# code -> [{system, name, entry_date}, ...]
_INDUSTRY_MAP = {}
_LOADED = False
_LOAD_TS = 0


def inject_industry(code, raw_mx_data):
    """由 AI 侧调用：注入单只股票的行业分类数据。
    raw_mx_data: mx_ashare_finance_data 返回结果中关于行业的部分
    格式: {"items": [["申万行业分类(2021)", "食品饮料-白酒Ⅱ-白酒Ⅲ", "2021-07-30"], ...]}
    """
    if not raw_mx_data:
        return
    items = raw_mx_data.get("items", []) or []
    with _LOCK:
        _INDUSTRY_MAP[code] = [
            {
                "system": it[0] if len(it) > 0 else "",
                "name": it[1] if len(it) > 1 else "",
                "entry_date": it[2] if len(it) > 2 else "",
            }
            for it in items if len(it) >= 2
        ]


def batch_inject(code_industry_map):
    """批量注入：{code: mx_response_items}。"""
    with _LOCK:
        for code, items in code_industry_map.items():
            _INDUSTRY_MAP[code] = [
                {
                    "system": it[0] if len(it) > 0 else "",
                    "name": it[1] if len(it) > 1 else "",
                    "entry_date": it[2] if len(it) > 2 else "",
                }
                for it in items if len(it) >= 2
            ]
        global _LOADED, _LOAD_TS
        _LOADED = True
        _LOAD_TS = time.time()


def get_industry(code, system=None):
    """查询行业分类。
    system: 指定体系如 '申万行业分类(2021)'，None 返回全部
    返回 list[dict] 或 dict"""
    with _LOCK:
        items = _INDUSTRY_MAP.get(code, [])
    if system:
        for it in items:
            if it["system"] == system:
                return it
        return None
    return items


def get_preferred_industry(code):
    """获取首选行业（申万2021）。
    返回 "食品饮料-白酒Ⅱ-白酒Ⅲ" 或 ""。
    """
    item = get_industry(code, "申万行业分类(2021)")
    if not item:
        item = get_industry(code, "东财行业(2016)")
    if not item and _INDUSTRY_MAP.get(code):
        item = _INDUSTRY_MAP[code][0]
    return item["name"] if item else ""


def get_industry_short(code):
    """获取简短行业名（最后一级）。
    返回 "白酒" 或 ""。
    """
    full = get_preferred_industry(code)
    if not full:
        return ""
    parts = full.split("-")
    return parts[-1] if parts else full


def is_loaded():
    """是否已加载批量数据。"""
    with _LOCK:
        return _LOADED


def loaded_count():
    """已加载的行业数据条数。"""
    with _LOCK:
        return len(_INDUSTRY_MAP)


def get_loaded_ts():
    """加载时间戳。"""
    with _LOCK:
        return _LOAD_TS
