# -*- coding: utf-8 -*-
"""隔夜持股分析：用 watchlist 窄名单跑选股引擎，输出候选池 + 大盘环境 + 隔夜建议。
用法: cd src && python3 ../scripts/overnight_analysis.py
（在 src 下运行以便 import config / fetcher / screener）
"""
import sys, os, json
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "src")
sys.path.insert(0, os.path.abspath(SRC))
os.chdir(os.path.abspath(SRC))  # 让 Fetcher 内部 import config 成功

from fetcher import Fetcher
from screener import Screener

cfg = json.load(open(os.path.join(HERE, "..", "config.json"), encoding="utf-8"))
f = Fetcher(cfg)
s = Screener(cfg, f)

codes = cfg["universe"]["watchlist"]
print(">>> 候选股池规模: %d 只 (watchlist 窄名单)" % len(codes))
print(">>> 开始选股...\n")

# 大盘环境
idx = f.get_indices()
print("=== 大盘环境 ===")
for c, q in idx.items():
    name = {"sh000001": "上证指数", "sz399001": "深证成指", "sz399006": "创业板指",
            "sh000300": "沪深300", "sh000905": "中证500"}.get(c, c)
    print("  %s: %s  %.2f%%" % (name, q.get("price"), q.get("pct")))
print()

res = s.screen(codes)
if not res:
    print("未选出任何标的。")
    sys.exit(0)

print("=== 候选池 (%d 只, 评分>=%d) ===" % (len(res), cfg["screen"].get("min_score", 0)))
print("  排名  代码       名称        评分   信号        涨幅   振幅   换手   量比   市值(亿)")
print("  ----  ---------  ----------  -----  ----------  -----  -----  -----  -----  -------")
for i, r in enumerate(res[:40], 1):
    sig = {"strong_buy": "强买", "buy": "买入", "watch": "观察", "weak": "弱"}.get(r["signal"], r["signal"])
    print("  %2d.  %-9s %-10s %5.1f  %-10s %5.2f%% %5.2f%% %5.2f%% %5.2f %7.0f" % (
        i, r["code"], r["name"][:8], r["score"], sig,
        r["pct"], r["amplitude"], r["turnover"], r["volume_ratio"], r["float_mv"]))

print("\n=== 强信号标的 (>=75) ===")
strong = [r for r in res if r["score"] >= 75]
if strong:
    for r in strong:
        print("  %s %s 评分%.1f | %s" % (r["code"], r["name"], r["score"], " / ".join(r["reasons"])))
else:
    print("  无强信号标的，市场偏弱或条件严格。")

print("\n=== 隔夜持股建议 ===")
buy = [r for r in res if r["score"] >= 60]
print("  可关注(>=60分): %d 只" % len(buy))
print("  优先(>=75分强买): %d 只" % len(strong))
for r in buy[:12]:
    fac = r["factors"]
    print("  · %s %s (%.1f分) 尾盘%.2f/涨幅%.2f/振幅%.2f/量能%.2f/均线%.2f/换手%.2f | %s" % (
        r["code"], r["name"], r["score"], fac["late_strength"], fac["pct_fit"],
        fac["amplitude_fit"], fac["volume_expand"], fac["ma_bull"], fac["turnover_fit"],
        r.get("industry", "")))

# 落盘 JSON 供后续生成报告
out = {"generated_at": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M"),
       "indices": idx, "candidates": res}
with open(os.path.join(HERE, "..", "data", "overnight_analysis.json"), "w", encoding="utf-8") as fp:
    json.dump(out, fp, ensure_ascii=False, indent=2)
print("\n>>> 结果已落盘 data/overnight_analysis.json")
