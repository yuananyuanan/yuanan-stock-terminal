#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
资讯题材 → 相关 A 股个股 映射模块
---------------------------------
把新闻题材（与 sync_news.TOPIC_KEYWORDS 的题材名一致）映射到申万/新浪行业分类的子串，
再在后端已加载的行业映射（Fetcher._INDUSTRY_MAP: code->行业名）中检索出对应个股。
个股名称取自本地 data/stock_index.json（code->{"_n":名称}）。

该模块纯逻辑、无网络依赖；行业映射由调用方（main.py）从已初始化的 Fetcher 传入，
因此在本机有网络时（后端启动即从新浪加载 2426 只行业映射）即可返回真实个股，
无网络/未加载时返回空列表（前端优雅降级）。
"""

# 题材 -> 行业名子串（命中任一即归入该题材相关个股）
TOPIC_INDUSTRIES = {
    "人形机器人": ["自动化设备", "专用设备", "通用设备", "机器人", "机械"],
    "AI算力": ["半导体", "元件", "光学光电子", "消费电子", "通信设备",
             "计算机设备", "计算机应用", "IT服务", "通信服务", "软件开发", "其他电子"],
    "大模型/AI应用": ["软件开发", "计算机应用", "IT服务", "传媒", "互联网电商",
                  "通信服务", "通信网络服务"],
    "半导体": ["半导体"],
    "新能源车": ["汽车零部件", "乘用车", "商用车", "摩托车", "电池", "光伏设备",
              "橡胶", "塑料", "汽车"],
    "创新药/医药": ["生物制品", "化学制药", "中药", "医疗器械", "医疗服务",
                "医疗美容", "个护用品", "医药商业"],
    "资源/有色": ["贵金属", "工业金属", "小金属", "能源金属", "钢铁", "煤炭",
               "石油", "采掘", "金属"],
    "地产链": ["房地产开发", "房地产服务", "房屋建设", "装修建材", "水泥",
            "玻璃玻纤", "家居用品", "专业工程", "基础建设"],
    "金融/券商": ["证券", "保险", "银行", "多元金融", "其他金融服务", "农商行", "城商行"],
    "军工": ["军工电子", "地面兵装", "航空装备", "航天装备", "航运装备", "国防军工"],
    "消费": ["白酒", "饮料乳品", "休闲食品", "调味发酵品", "食品加工", "养殖业",
          "种植业", "零售", "旅游", "酒店", "家电", "服装家纺", "化妆品",
          "美容护理", "个护用品", "文娱用品"],
    "港股/中概": [],
    "低空经济": ["航空装备", "航天装备", "通用设备", "专用设备", "自动化设备", "机场"],
    "商业航天": ["航天装备", "航空装备", "通信设备", "卫星", "军工电子"],
    "化工": ["化学制品", "化学原料", "橡胶", "塑料", "农化制品", "化学纤维",
          "炼化及贸易", "油服工程"],
}


def topic_to_stocks(industry_map: dict, name_map: dict, topic_title: str, limit: int = 12) -> list:
    """
    返回题材相关 A 股个股列表：[{code, name, industry}, ...]
    industry_map: code -> 行业名（来自 Fetcher._INDUSTRY_MAP）
    name_map:     code -> {"_n": 名称} 或 名称字符串（来自 stock_index.json）
    """
    subs = TOPIC_INDUSTRIES.get(topic_title)
    if not subs:
        return []
    out = []
    seen = set()
    for code, ind in industry_map.items():
        if not ind:
            continue
        if any(s in ind for s in subs):
            if code in seen:
                continue
            seen.add(code)
            nm = code
            v = name_map.get(code)
            if isinstance(v, dict):
                nm = v.get("_n") or code
            elif isinstance(v, str):
                nm = v
            out.append({"code": code, "name": nm, "industry": ind})
    out.sort(key=lambda x: (x["industry"], x["name"]))
    return out[:limit]
