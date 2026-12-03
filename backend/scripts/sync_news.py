#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
资讯题材星链 · 真实数据接入脚本
--------------------------------
从本机可达的新浪滚动财经新闻公开接口拉取真实资讯，按关键词聚类成「题材」，
落盘为 backend/data/news_cache/<date>.json，格式与 news_pipeline.py 完全兼容。

特性：
- 纯标准库（urllib），无需任何第三方依赖，后端可定时/重启自动刷新
- 自动过滤非财经条目、按题材聚类、估算 heat/catalyst/credibility/impact
- 自动接上「前一日同题材」的跨日逻辑线（prev_topic_id）
- 增量：若当日文件已存在，追加新拉到的题材（按 id 去重），不覆盖

用法：
  python3 backend/scripts/sync_news.py            # 同步今天
  python3 backend/scripts/sync_news.py --date 2026-08-13 --num 100
"""
import json
import os
import re
import sys
import time
import datetime
import urllib.request
from collections import defaultdict
from pathlib import Path

# 让本脚本既可被 main.py 以 `import sync_news` 调用，也可作为独立脚本运行，
# 从而能复用 services/topic_alias.py 的跨日归一逻辑。
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)
from services.topic_alias import canonical_concept  # noqa: E402

NEWS_DIR = Path(__file__).resolve().parent.parent / "data" / "news_cache"
NEWS_DIR.mkdir(parents=True, exist_ok=True)
STATUS_PATH = NEWS_DIR / "_last_sync_status.json"  # 落盘校验 + 异常告警状态文件

# 人工补全 / 非真实接口的 source 标识关键词（用于区分真实拉取与脉络补全）
_MANUAL_MARKERS = ["补全", "complement", "manual"]


def _write_status(date_str: str, ok: bool, **extra) -> None:
    """写入最近一次同步的状态（成功/失败），供自动化与前端读取做异常告警。"""
    try:
        payload = {"date": date_str, "ok": ok, "ts": int(time.time()), **extra}
        STATUS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def validate_file(fp: Path) -> tuple[bool, str]:
    """落盘校验：文件可解析、题材非空、每条题材字段齐全。"""
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception as e:
        return False, f"json解析失败: {e}"
    topics = d.get("topics") or []
    if not topics:
        return False, "题材为空"
    for t in topics:
        if "id" not in t or "title" not in t or "news" not in t:
            return False, f"题材字段缺失: {t.get('title', '?')}"
    return True, f"ok: {len(topics)} 题材 / {sum(len(t['news']) for t in topics)} 新闻"

SINA_ROLL = "https://feed.sina.com.cn/api/roll/get?pageid=153&lid=2509&num={num}&version=1"

# 题材关键词权重词典：每条新闻只归入「得分最高」的题材，避免重复节点。
# 权重约定：强信号=3（专属术语/个股），中=2，弱/宽泛=1（需配合其它信号才归类）。
# 故意去掉原版过宽词：汽车、消费、金属（易误伤），改为更具体的下位词。
TOPIC_KEYWORDS = {
    "人形机器人": [("机器人", 2), ("人形", 3), ("具身智能", 3), ("宇树", 3), ("优必选", 3), ("空心杯", 3), ("减速器", 3), ("伺服", 2)],
    "AI算力": [("算力", 3), ("AI芯片", 3), ("GPU", 3), ("英伟达", 3), ("光模块", 3), ("CPO", 3), ("液冷", 2), ("数据中心", 2), ("智算", 3), ("IDC", 2), ("云计算", 1)],
    "大模型/AI应用": [("大模型", 3), ("DeepSeek", 3), ("ChatGPT", 3), ("AI应用", 3), ("AI助手", 3), ("生成式AI", 3), ("人工智能", 2), ("AI", 1)],
    "半导体": [("半导体", 3), ("芯片", 3), ("集成电路", 3), ("光刻", 3), ("存储", 3), ("MCU", 2), ("晶圆", 3), ("封测", 2), ("寒武纪", 3), ("海力士", 3), ("三星电子", 3), ("中芯", 3)],
    "新能源车": [("新能源", 2), ("锂电", 3), ("固态电池", 3), ("储能", 3), ("充电桩", 3), ("比亚迪", 3), ("蔚来", 3), ("特斯拉", 3), ("新能源车", 3), ("动力电池", 3), ("碳酸锂", 3), ("光伏", 2)],
    "创新药/医药": [("创新药", 3), ("CRO", 3), ("医药", 3), ("生物制药", 3), ("疫苗", 3), ("医疗", 2), ("CXO", 3), ("中医药", 3)],
    "资源/有色": [("黄金", 3), ("铜", 2), ("稀土", 3), ("铝", 2), ("钢铁", 2), ("煤炭", 3), ("锂矿", 3), ("有色", 3), ("铁矿石", 2), ("锌", 2), ("镍", 2)],
    "地产链": [("地产", 3), ("房地产", 3), ("楼市", 3), ("棚改", 2), ("保障房", 2), ("物业", 2), ("不动产", 2)],
    "金融/券商": [("券商", 2), ("银行", 2), ("保险", 2), ("降准", 3), ("货币政策", 3), ("证监会", 3), ("IPO", 2), ("再融资", 2), ("央行", 3)],
    "军工": [("军工", 3), ("国防", 3), ("无人机", 3), ("导弹", 3), ("航天", 2), ("中航", 3), ("卫星", 1), ("航母", 3), ("兵装", 3)],
    "消费": [("白酒", 3), ("零售", 3), ("家电", 3), ("免税", 3), ("餐饮", 2), ("旅游", 3), ("消费电子", 3), ("美妆", 2), ("珠宝", 2)],
    "港股/中概": [("港股", 2), ("中概", 2), ("恒生", 2), ("腾讯", 3), ("阿里", 3), ("美团", 3), ("京东", 3), ("小米", 2), ("网易", 3)],
    "低空经济": [("低空", 3), ("eVTOL", 3), ("飞行汽车", 3), ("通航", 2), ("无人机", 1)],
    "商业航天": [("商业航天", 3), ("火箭", 3), ("卫星互联网", 3), ("星座", 3), ("卫星", 1), ("航天发射", 3)],
    "化工": [("化工", 3), ("化纤", 2), ("轮胎", 2), ("MDI", 3), ("钛白粉", 3), ("纯碱", 3)],
}

# 软文/导流质检：命中即视为低价值，丢弃（避免污染题材星链）
FLUFF_MARKERS = ["APP五大优势", "成为标配", "用什么APP", "开户攻略", "怎么开户", "限时福利", "一键开通", "扫码下载"]

# 个股/行业专名 → 题材（强信号，权重3）：命中即大概率归该题材，显著提升聚类精度。
# 与 TOPIC_KEYWORDS 同结构，在 score_topics 中叠加计算。
PROPER_NOUNS = {
    "半导体": [("中芯国际", 3), ("寒武纪", 3), ("北方华创", 3), ("韦尔股份", 3), ("兆易创新", 3), ("长电科技", 3), ("卓胜微", 3), ("中微公司", 3)],
    "AI算力": [("英伟达", 3), ("中际旭创", 3), ("新易盛", 3), ("天孚通信", 3), ("工业富联", 3), ("浪潮信息", 3), ("沪电股份", 3), ("胜宏科技", 3)],
    "大模型/AI应用": [("OpenAI", 3), ("Anthropic", 3), ("Claude", 3), ("GPT", 3), ("Gemini", 3), ("文心一言", 3), ("通义", 3), ("豆包", 3), ("百度", 2), ("微软", 2), ("谷歌", 2)],
    "新能源车": [("宁德时代", 3), ("比亚迪", 3), ("特斯拉", 3), ("蔚来", 3), ("小鹏", 3), ("理想", 3), ("亿纬锂能", 3), ("天齐锂业", 3), ("赣锋锂能", 3), ("赛力斯", 3)],
    "创新药/医药": [("恒瑞医药", 3), ("药明康德", 3), ("百济神州", 3), ("智飞生物", 3), ("迈瑞医疗", 3), ("长春高新", 3)],
    "资源/有色": [("紫金矿业", 3), ("山东黄金", 3), ("江西铜业", 3), ("中国铝业", 3), ("洛阳钼业", 3), ("天齐锂业", 2), ("赣锋锂能", 2)],
    "地产链": [("万科", 3), ("保利发展", 3), ("招商蛇口", 3), ("碧桂园", 3), ("龙湖", 3), ("金地集团", 3)],
    "金融/券商": [("中信证券", 3), ("华泰证券", 3), ("东方财富", 3), ("招商银行", 3), ("工商银行", 3), ("中国平安", 3), ("中信银行", 3)],
    "军工": [("中航沈飞", 3), ("航发动力", 3), ("中航光电", 3), ("中国船舶", 3), ("中航西飞", 3)],
    "消费": [("贵州茅台", 3), ("五粮液", 3), ("伊利股份", 3), ("海天味业", 3), ("中国中免", 3), ("美的集团", 3), ("格力电器", 3), ("海尔智家", 3), ("洋河股份", 3)],
    "港股/中概": [("腾讯", 3), ("阿里", 3), ("美团", 3), ("京东", 3), ("小米", 3), ("网易", 3), ("快手", 3), ("拼多多", 3), ("携程", 3)],
    "低空经济": [("亿航智能", 3), ("万丰奥威", 3), ("宗申动力", 3), ("中信海直", 3)],
    "商业航天": [("SpaceX", 3), ("星链", 3), ("蓝箭", 3), ("银河航天", 3), ("星际荣耀", 3)],
    "化工": [("万华化学", 3), ("华鲁恒升", 3), ("荣盛石化", 3), ("桐昆股份", 3)],
}

POS_WORDS = ["涨", "利好", "突破", "增长", "增持", "回购", "中标", "订单", "涨停", "大增", "上调", "扩产"]
NEG_WORDS = ["跌", "利空", "下滑", "减持", "暴雷", "暴跌", "退市", "亏损", "下调", "违约", "风险"]
HOT_WORDS = ["重磅", "突发", "重大", "紧急", "央行", "政治局", "国常会", "涨停", "跌停", "证监会"]


def fetch_sina(num: int = 80) -> list:
    url = SINA_ROLL.format(num=num)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; NewsSync/1.0)"})
    with urllib.request.urlopen(req, timeout=12) as r:
        d = json.loads(r.read().decode("utf-8"))
    return d.get("result", {}).get("data", [])


def is_finance(it: dict) -> bool:
    u = it.get("url", "") or ""
    return any(k in u for k in ["/stock/", "/money/", "/finance/", "/bond/", "/fund/", "/forex/", "/futures/", "/roll/"])


def score_topics(title: str, intro: str) -> dict:
    """返回 {题材: 得分}，得分=命中关键词权重之和（含个股/行业专名强信号）"""
    text = f"{title or ''} {intro or ''}"
    scores = {}
    for t, kws in TOPIC_KEYWORDS.items():
        s = sum(w for kw, w in kws if kw in text)
        if s > 0:
            scores[t] = s
    for t, kws in PROPER_NOUNS.items():
        s = sum(w for kw, w in kws if kw in text)
        if s > 0:
            scores[t] = scores.get(t, 0) + s
    return scores


def best_topic(title: str, intro: str) -> str | None:
    """取得分最高的题材（并列时按词典顺序，稳定可复现）。每条新闻只归一个题材。"""
    scores = score_topics(title, intro)
    if not scores:
        return None
    return max(scores.items(), key=lambda kv: kv[1])[0]


def is_fluff(title: str, intro: str) -> bool:
    t = f"{title or ''} {intro or ''}"
    return any(k in t for k in FLUFF_MARKERS)


def sent_of(text: str) -> str:
    if any(w in text for w in NEG_WORDS):
        return "neg"
    if any(w in text for w in POS_WORDS):
        return "pos"
    return "neu"


def impact_of(text: str) -> int:
    base = 70
    if any(w in text for w in HOT_WORDS):
        base += 14
    elif any(w in text for w in POS_WORDS + NEG_WORDS):
        base += 6
    return min(96, base)


def cred_of(it: dict) -> int:
    # 新浪滚动默认给中等可信度；带 keywords/subject 的略高
    base = 72
    if it.get("keywords"):
        base += 4
    if it.get("subjectid"):
        base += 3
    return min(92, base)


def slug(s: str) -> str:
    # 中文标题 → 简短 ascii 标识
    h = 0
    for ch in s:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return f"kw{h % 100000:05d}"


def hhmm(ctime) -> str:
    try:
        return time.strftime("%H:%M", time.localtime(int(ctime)))
    except Exception:
        return "--:--"


# 去除导语里的时间/电头前缀，做成更像「一句话总结」的摘要
_BOILER = [
    r'^\d{4}年\d{1,2}月\d{1,2}日[，,]?',
    r'^（?\d{1,2}月\d{1,2}日[）]?讯[（(]?.*?[）)]?',
    r'^.*?讯（.*?）',
    r'^观点地产网\s*',
    r'^财联社\d*日?讯[（(]?.*?[）)]?',
    r'^证券时报[电子报]*[（(]?.*?[）)]?',
    r'^上证报.*?讯[（(]?.*?[）)]?',
    r'^摘要\s*',
    r'^导读\s*',
    r'^【[^】]*】',
]


def clean_summary(intro: str, maxlen: int = 72) -> str:
    s = (intro or "").strip()
    for p in _BOILER:
        s = re.sub(p, "", s).strip()
    s = s.strip(" ，,。.;；、（(【[")
    if not s:
        s = intro or ""
    if len(s) > maxlen:
        s = s[:maxlen].rstrip(" ，,。.;；、") + "…"
    return s


def _title_key(title: str) -> str:
    """题材名归一化：取斜杠前主干（兼容「AI算力/算力租赁」这类命名）"""
    return (title or "").split("/")[0].strip()


def prev_id_for(date_str: str, title: str, sectors: list | None = None) -> str | None:
    """跨日连线：向后回溯最多 7 天，在「存在的」前序日期里按「归一概念」匹配。

    只查前一天会在缺文件（如周末/未同步日）时断链；改为回溯可用日期。
    匹配维度：题材名 + 板块 共同归一为概念（canonical_concept），兼容 8/1–8/11 短名
    与 8/13 关键词聚类两套命名体系（如「半导体↔PCB」「资源/有色↔贵金属」「新能源车↔锂电」）。
    """
    try:
        d = datetime.datetime.strptime(date_str, "%Y-%m-%d")
    except Exception:
        return None
    cur = canonical_concept(title, sectors)
    if not cur:
        return None
    for back in range(1, 8):  # 前一天 → 前 7 天
        prev = (d - datetime.timedelta(days=back)).strftime("%Y-%m-%d")
        fp = NEWS_DIR / f"{prev}.json"
        if not fp.exists():
            continue
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        for t in data.get("topics", []):
            pk = canonical_concept(t.get("title", ""), t.get("related_sectors"))
            if pk and pk == cur:
                return t.get("id")
    return None


def build_topics(date_str: str, items: list) -> list:
    # 单条新闻只归入「最匹配」的题材，避免重复节点污染星链
    grouped: dict[str, list] = defaultdict(list)
    seen_titles: set[str] = set()  # 同日内标题去重（原始 feed 偶发重复）
    for it in items:
        title = it.get("title", "")
        intro = it.get("intro") or it.get("summary") or ""
        if not title:
            continue
        if is_fluff(title, intro):
            continue
        if title in seen_titles:
            continue
        seen_titles.add(title)
        tname = best_topic(title, intro)
        if not tname:
            continue
        news = {
            "title": title,
            "source": "新浪财经",
            "sentiment": sent_of(title + intro),
            "impact": impact_of(title + intro),
            "time": hhmm(it.get("ctime")),
            "url": it.get("url", ""),
            "cred": cred_of(it),
            "summary": clean_summary(intro) if intro else title,
        }
        grouped[tname].append(news)

    out = []
    for tname, newslist in grouped.items():
        if not newslist:
            continue
        newslist = newslist[:8]
        n = len(newslist)
        heat = min(95, 48 + n * 9)
        cat = min(95, 42 + n * 7)
        cred = round(sum(x["cred"] for x in newslist) / n)
        # 题材摘要：多条新闻的聚合概述（取前 3 条标题提炼主线），而非单条截断
        top = [x["title"] for x in newslist[:3]]
        agg = "；".join(t[:20] for t in top)
        summary = (f"共{n}条：" + agg) if n > 1 else agg
        out.append({
            "id": f"t{date_str[5:7]}{date_str[8:10]}_{slug(tname)}",
            "title": tname,
            "heat": heat,
            "catalyst": cat,
            "credibility": cred,
            "related_sectors": [tname],
            "summary": summary,
            "prev_topic_id": prev_id_for(date_str, tname, [tname]),
            "news": newslist,
        })
    # 按热度排序
    out.sort(key=lambda t: t["heat"], reverse=True)
    return out


def sync(date_str: str, num: int) -> dict:
    fp = NEWS_DIR / f"{date_str}.json"
    existing = {}
    if fp.exists():
        try:
            existing = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    # 仅在「已存在文件确为人工补全」时才标记 +manual；重跑真实接口不算人工
    prev_source = (existing.get("source") or "")
    is_prev_manual = any(m in prev_source for m in _MANUAL_MARKERS)

    try:
        raw = fetch_sina(num)
    except Exception as e:
        # 取数失败：保留已有文件，写失败状态供告警，向上抛出
        _write_status(date_str, False, error=f"fetch_sina失败: {e}", topics=len(existing.get("topics", [])))
        raise

    fin = [it for it in raw if is_finance(it)]
    topics = build_topics(date_str, fin)

    old_topics = {t["id"]: t for t in existing.get("topics", [])}
    merged = dict(old_topics)
    for t in topics:
        merged[t["id"]] = t  # 新拉到的覆盖/追加
    out_obj = {
        "date": date_str,
        "source": "sina_roll_auto" + ("+manual" if is_prev_manual else ""),
        "topics": list(merged.values()),
    }
    fp.write_text(json.dumps(out_obj, ensure_ascii=False, indent=1), encoding="utf-8")

    ok, msg = validate_file(fp)
    _write_status(date_str, ok, raw=len(raw), finance=len(fin),
                  topics=len(out_obj["topics"]), detail=msg)
    return {"date": date_str, "total_raw": len(raw), "finance": len(fin),
            "topics_written": len(out_obj["topics"]), "validated": ok,
            "validation_msg": msg, "path": str(fp)}


def main():
    date_str = sys.argv[sys.argv.index("--date") + 1] if "--date" in sys.argv else datetime.date.today().strftime("%Y-%m-%d")
    num = 80
    if "--num" in sys.argv:
        num = int(sys.argv[sys.argv.index("--num") + 1])
    try:
        res = sync(date_str, num)
        print(json.dumps(res, ensure_ascii=False))
    except Exception as e:
        _write_status(date_str, False, error=str(e))
        print(json.dumps({"date": date_str, "ok": False, "error": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
