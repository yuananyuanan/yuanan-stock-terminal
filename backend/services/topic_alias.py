# -*- coding: utf-8 -*-
"""
跨日题材「归一别名表」——把不同命名/来源时期的题材名映射到统一的「概念」(canonical concept)，
使星链能跨日连线，而不依赖同步时写死的 prev_topic_id。

背景：
- 8/1–8/11 用「短名」题材（半导体/PCB/机器人/贵金属…），8/13 起用「关键词聚类 + kw哈希」题材
  （半导体/资源有色/新能源车/金融券商…），二者命名体系不同，仅 AI算力 能直接对齐。
- 仅靠 prev_topic_id（同步时按标题精确匹配）会大面积断链。本表用「题材名 + 板块」双维度归一，
  让同概念题材跨日接上。

匹配优先级：题材名(斜杠前主干) → 板块(related_sectors) → 斜杠主干兜底。
"""
from __future__ import annotations


def _title_key(title: str) -> str:
    """取斜杠前主干（兼容「AI算力/算力租赁」这类命名）。"""
    return (title or "").split("/")[0].strip()


# 题材名（斜杠前主干） → 概念
CANON_TITLE = {
    # 8/13 关键词聚类题材（部分带斜杠，取主干）
    "AI算力": "ai",
    "大模型": "ai",
    "半导体": "semi",
    "资源": "resource",
    "新能源车": "ev",
    "金融": "finance",
    "港股": "hk",
    "消费": "consume",
    # 8/1–8/11 历史题材（短名，部分带斜杠取主干）
    "算力租赁": "ai",
    "人形机器人": "robot",
    "创新药": "med",
    "PCB": "semi",
    "贵金属": "resource",
    "锂电": "ev",
    "油气": "resource",
    "煤炭": "resource",
    "航天装备": "space",
    "新股": "finance",       # 资本市场/券商属性，与「金融/券商」同概念
    "昨日连板": "zb",
}

# 板块(related_sectors 子项) → 概念（题材名未命中时的二级归一）
SECTOR_CANON = {
    "半导体": "semi", "芯片": "semi", "集成电路": "semi", "PCB": "semi",
    "MLCC": "semi", "元件": "semi", "CPO": "ai", "光模块": "ai",
    "算力租赁": "ai", "通信设备": "ai",
    "贵金属": "resource", "小金属": "resource", "工业金属": "resource", "有色": "resource",
    "锂电": "ev", "电池": "ev", "动力电池": "ev", "固态电池": "ev",
    "创新药": "med", "CRO": "med", "医药": "med", "化学制药": "med",
    "人形机器人": "robot", "机器人概念": "robot", "空心杯电机": "robot",
    "商业航天": "space", "航天装备Ⅱ": "space",
    "白酒": "consume", "免税": "consume", "零售": "consume",
}


def canonical_concept(title: str, sectors: list | None = None) -> str | None:
    """把题材归一为一个稳定的概念 key，用于跨日匹配。

    - 题材名（斜杠前主干）命中优先；
    - 否则用板块(related_sectors) 归一；
    - 都没有则返回斜杠主干本身作为兜底（保证同题材名仍能对齐）。
    """
    key = _title_key(title)
    if key in CANON_TITLE:
        return CANON_TITLE[key]
    if sectors:
        for s in sectors:
            if s in SECTOR_CANON:
                return SECTOR_CANON[s]
    return key or None
