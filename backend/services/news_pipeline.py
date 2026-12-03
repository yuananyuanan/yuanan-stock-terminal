# -*- coding: utf-8 -*-
"""
新闻流数据层（quick-channel 版）
- 读取 backend/data/news_cache/<date>.json（agent 经 westock 预取的当日资讯）
- 计算题材评分、跨日逻辑线(prev_topic_id)、同日期共同重点题材连线
- 正式阶段由爬虫落 DuckDB 后替换本模块，接口保持不变
"""
from __future__ import annotations
import json
import os
import re
from pathlib import Path
from typing import Optional

from .topic_alias import canonical_concept

NEWS_DIR = Path(__file__).resolve().parent.parent / "data" / "news_cache"
SHARED_SECTOR_MIN_SCORE = 70  # 仅“重点题材”之间才画共同题材连线

# 来源权威性映射（用于单条新闻可信度估算）
_SOURCE_CRED = {
    "华尔街见闻": 88, "财联社": 86, "券商中国": 84, "中国证券报": 84, "每日经济新闻": 80,
    "高盛": 90, "腾讯自选股": 78, "腾讯自选股综合": 76, "金十数据": 74, "东方财富研究中心": 78,
    "格隆汇": 70, "机构研报": 85,
}


def _news_cred(src: str, sentiment: str) -> int:
    base = _SOURCE_CRED.get(src, 72)
    # 中性/多空分明的新闻更可信，纯单边情绪略降
    if sentiment == "neu":
        base += 4
    elif sentiment in ("pos", "neg"):
        base -= 2
    return max(55, min(96, base))


def _news_summary(src: str, title: str) -> str:
    # 一句话总结：来源 + 核心事件提炼（标题已浓缩，直接引用）
    s = src or "市场"
    return f"{s}：{title}"


def _score(t: dict) -> int:
    heat = t.get("heat", 0)
    cat = t.get("catalyst", 0)
    cred = t.get("credibility", 70)
    return round(0.45 * heat + 0.45 * cat + 0.10 * cred)


def _load_all() -> dict:
    topics: list[dict] = []
    dates: set[str] = set()
    date_meta: dict[str, dict] = {}
    _manual_markers = ("补全", "complement", "manual")
    if NEWS_DIR.exists():
        for f in sorted(NEWS_DIR.glob("*.json")):
            if not re.match(r"^\d{4}-\d{2}-\d{2}\.json$", f.name):
                continue  # 跳过 _last_sync_status.json 等非日期缓存文件
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            date = d.get("date") or f.stem
            dates.add(date)
            src = d.get("source", "")
            date_meta[date] = {
                "source": src,
                "complemented": any(m in src for m in _manual_markers),
            }
            for t in d.get("topics", []):
                t = dict(t)
                t["date"] = date
                t.setdefault("score", _score(t))
                # 为每条新闻注入可信度与一句话总结
                for n in t.get("news", []):
                    n = dict(n)
                    if "cred" not in n:
                        n["cred"] = _news_cred(n.get("source", ""), n.get("sentiment", "neu"))
                    if "summary" not in n:
                        n["summary"] = _news_summary(n.get("source", ""), n.get("title", ""))
                    # 替换原 news 列表中的 dict（保持可序列化）
                    idx = t["news"].index(n) if n in t["news"] else None
                # 重写 news 列表（注入后）
                t["news"] = [
                    {**nn, "cred": nn.get("cred", _news_cred(nn.get("source", ""), nn.get("sentiment", "neu"))),
                     "summary": nn.get("summary", _news_summary(nn.get("source", ""), nn.get("title", "")))}
                    for nn in t.get("news", [])
                ]
                topics.append(t)
    return {"dates": sorted(dates), "topics": topics, "dateMeta": date_meta}


def _build_edges(topics: list[dict]) -> list[dict]:
    by_id = {t["id"]: t for t in topics}
    edges: list[dict] = []
    seen: set[tuple[str, str]] = set()
    # 跨日逻辑线：prev_topic_id 指向存在的题材即连线（无向）
    for t in topics:
        pid = t.get("prev_topic_id")
        if pid and pid in by_id:
            key = tuple(sorted((pid, t["id"])))
            if key not in seen:
                seen.add(key)
                edges.append({
                    "from": pid, "to": t["id"],
                    "type": "cross-date",
                    "weight": min(t["score"], by_id[pid]["score"]),
                })

    # 别名归一兜底：对 prev_topic_id 为空、但在更早日期存在「同概念题材」的，补一条跨日线。
    # 概念由「题材名 + 板块」共同归一（services/topic_alias），兼容 8/1–8/11 短名与
    # 8/13 关键词聚类两套命名体系。取日期最近的同概念前驱，避免只靠同步时写死的
    # prev_topic_id 而大面积断链。
    for t in topics:
        if t.get("prev_topic_id"):
            continue
        cur = canonical_concept(t.get("title", ""), t.get("related_sectors"))
        if not cur:
            continue
        best = None
        for u in topics:
            if u is t or u["date"] >= t["date"]:
                continue
            if canonical_concept(u.get("title", ""), u.get("related_sectors")) == cur:
                if best is None or u["date"] > best["date"]:
                    best = u
        if best:
            key = tuple(sorted((best["id"], t["id"])))
            if key not in seen:
                seen.add(key)
                edges.append({
                    "from": best["id"], "to": t["id"],
                    "type": "cross-date",
                    "weight": min(t["score"], best["score"]),
                })
                # 回填 prev_topic_id，让 API 题材也携带跨日 lineage（前端/校验可见）
                t["prev_topic_id"] = best["id"]
    # 同日期“共同重点题材”连线：两题材共享板块且均达重点分
    for i, a in enumerate(topics):
        for b in topics[i + 1:]:
            if a["date"] != b["date"]:
                continue
            if a["score"] < SHARED_SECTOR_MIN_SCORE or b["score"] < SHARED_SECTOR_MIN_SCORE:
                continue
            shared = set(a.get("related_sectors", [])) & set(b.get("related_sectors", []))
            if shared:
                key = tuple(sorted((a["id"], b["id"])))
                if key not in seen:
                    seen.add(key)
                    edges.append({
                        "from": a["id"], "to": b["id"],
                        "type": "shared-subtopic",
                        "weight": min(a["score"], b["score"]),
                        "sectors": list(shared),
                    })
    return edges


def get_topics(date: Optional[str] = None) -> dict:
    data = _load_all()
    if date:
        data["topics"] = [t for t in data["topics"] if t["date"] == date]
        ids = {t["id"] for t in data["topics"]}
        data["edges"] = [e for e in _build_edges(data["topics"]) if e["from"] in ids and e["to"] in ids]
    else:
        data["edges"] = _build_edges(data["topics"])
    return data


def get_topic(tid: str) -> Optional[dict]:
    for t in _load_all()["topics"]:
        if t["id"] == tid:
            return t
    return None
