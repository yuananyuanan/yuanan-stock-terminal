# -*- coding: utf-8 -*-
"""读取 data/overnight_analysis.json，生成隔夜持股分析 HTML 报告。"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
d = json.load(open(os.path.join(ROOT, "data", "overnight_analysis.json"), encoding="utf-8"))
cands = d["candidates"]
idx = d.get("indices", {})

IDX_NAME = {"sh000001": "上证指数", "sz399001": "深证成指", "sz399006": "创业板指",
            "sh000300": "沪深300", "sh000905": "中证500", "sh000016": "上证50",
            "sz399673": "创业板50"}
sig_map = {"strong_buy": ("强买", "#4ade80"), "buy": ("买入", "#fbbf24"),
           "watch": ("观察", "#60a5fa"), "weak": ("弱", "#94a3b8")}

def fbar(v, color="#fbbf24"):
    pct = max(0, min(100, v * 100))
    return f'<div class="bar"><span style="width:{pct:.0f}%;background:{color}"></span></div>'

idx_rows = ""
for c, q in idx.items():
    nm = IDX_NAME.get(c, c)
    pct = q.get("pct", 0)
    col = "#f87171" if pct < 0 else "#4ade80"
    idx_rows += f'<div class="idx-row"><span class="idx-name">{nm}</span><span class="idx-pct" style="color:{col}">{pct:+.2f}%</span></div>'

cards = ""
for i, r in enumerate(cands, 1):
    sig, scol = sig_map.get(r["signal"], ("-", "#888"))
    fac = r["factors"]
    ma = r.get("ma_values", {})
    ma_str = " / ".join(f"{k.upper()}:{v}" for k, v in ma.items()) if ma else "—"
    industry = r.get("industry") or "—"
    cards += f"""
    <div class="stock">
      <div class="stock-head">
        <span class="rank">#{i}</span>
        <span class="sname">{r['name']}</span>
        <span class="scode">{r['code']}</span>
        <span class="score" style="color:{scol}">{r['score']:.1f}</span>
        <span class="sig" style="background:{scol}22;color:{scol};border:1px solid {scol}55">{sig}</span>
      </div>
      <div class="stock-sub">{industry} · 涨幅 {r['pct']:.2f}% · 振幅 {r['amplitude']:.2f}% · 换手 {r['turnover']:.2f}% · 量比 {r['volume_ratio']:.2f} · 流通市值 {r['float_mv']:.0f}亿</div>
      <div class="ma">均线: {ma_str}</div>
      <div class="factors">
        <div class="frow"><label>尾盘强度</label>{fbar(fac['late_strength'], '#fb7185')}<b>{fac['late_strength']:.2f}</b></div>
        <div class="frow"><label>涨幅适配</label>{fbar(fac['pct_fit'], '#fbbf24')}<b>{fac['pct_fit']:.2f}</b></div>
        <div class="frow"><label>振幅适配</label>{fbar(fac['amplitude_fit'], '#fbbf24')}<b>{fac['amplitude_fit']:.2f}</b></div>
        <div class="frow"><label>量能放量</label>{fbar(fac['volume_expand'], '#fbbf24')}<b>{fac['volume_expand']:.2f}</b></div>
        <div class="frow"><label>均线多头</label>{fbar(fac['ma_bull'], '#4ade80')}<b>{fac['ma_bull']:.2f}</b></div>
        <div class="frow"><label>换手适配</label>{fbar(fac['turnover_fit'], '#fbbf24')}<b>{fac['turnover_fit']:.2f}</b></div>
      </div>
    </div>"""

n_buy = sum(1 for r in cands if r["signal"] in ("strong_buy", "buy"))
n_strong = sum(1 for r in cands if r["signal"] == "strong_buy")

html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>隔夜持股分析 · {d['generated_at']}</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin:0; font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  background: radial-gradient(1200px 800px at 70% -10%, #1b2436 0%, #0b0e16 55%, #070a11 100%);
  color:#e6ebf2; padding:28px; }}
.wrap {{ max-width: 980px; margin: 0 auto; }}
header {{ font-size: 22px; font-weight: 800; letter-spacing: .5px; margin-bottom: 4px; }}
.sub {{ color:#8a97ab; font-size: 13px; margin-bottom: 16px; }}
.warn {{ background: rgba(251,191,36,.10); border:1px solid rgba(251,191,36,.4); color:#fcd34d;
  padding:12px 16px; border-radius:12px; font-size:13.5px; line-height:1.6; margin-bottom:18px; }}
section {{ background: rgba(255,255,255,.04); border:1px solid rgba(255,255,255,.08);
  border-radius:16px; padding:18px 20px; margin-bottom:16px; backdrop-filter: blur(12px); }}
.h2 {{ font-size:15px; font-weight:700; color:#cdd7e6; margin:0 0 12px; }}
.idx-grid {{ display:grid; grid-template-columns: repeat(auto-fill,minmax(150px,1fr)); gap:10px; }}
.idx-row {{ display:flex; justify-content:space-between; background:rgba(255,255,255,.03);
  padding:9px 12px; border-radius:10px; font-size:13px; }}
.idx-name {{ color:#b7c2d3; }} .idx-pct {{ font-weight:700; font-variant-numeric:tabular-nums; }}
.stock {{ background:rgba(255,255,255,.03); border:1px solid rgba(255,255,255,.07);
  border-radius:14px; padding:14px 16px; margin-bottom:12px; }}
.stock-head {{ display:flex; align-items:center; gap:10px; }}
.rank {{ font-size:12px; color:#8a97ab; }}
.sname {{ font-size:16px; font-weight:700; }}
.scode {{ font-size:12px; color:#7b8794; }}
.score {{ margin-left:auto; font-size:22px; font-weight:800; font-variant-numeric:tabular-nums; }}
.sig {{ font-size:12px; font-weight:700; padding:3px 10px; border-radius:8px; }}
.stock-sub {{ font-size:12px; color:#9aa7ba; margin:6px 0; }}
.ma {{ font-size:11.5px; color:#7b8794; margin-bottom:10px; }}
.factors {{ display:grid; grid-template-columns: 1fr 1fr; gap:6px 18px; }}
.frow {{ display:flex; align-items:center; gap:8px; font-size:12px; }}
.frow label {{ width:56px; color:#9aa7ba; flex-shrink:0; }}
.frow b {{ width:30px; text-align:right; color:#cdd7e6; font-variant-numeric:tabular-nums; }}
.bar {{ flex:1; height:7px; background:rgba(255,255,255,.08); border-radius:5px; overflow:hidden; }}
.bar span {{ display:block; height:100%; border-radius:5px; }}
.advice {{ font-size:13.5px; line-height:1.8; }}
.advice li {{ margin-bottom:6px; }}
.kpi {{ display:flex; gap:14px; margin-bottom:12px; }}
.kpi div {{ flex:1; background:rgba(255,255,255,.03); border-radius:12px; padding:12px; text-align:center; }}
.kpi .n {{ font-size:26px; font-weight:800; }} .kpi .t {{ font-size:12px; color:#9aa7ba; }}
.foot {{ color:#5d6b80; font-size:11.5px; text-align:center; margin-top:18px; line-height:1.6; }}
</style></head><body><div class="wrap">
<header>🌙 隔夜持股分析</header>
<div class="sub">生成时间：{d['generated_at']} · 候选池：watchlist 窄名单（113 只）</div>

<div class="warn">⚠️ <b>当前为盘中快照（14:30），非尾盘收盘前。</b>隔夜持股法的核心买入时点是尾盘（14:45–15:00），本报告的「尾盘强度」因子此刻按最低值 0.25 计（盘中无法评估尾盘拉升）。<b>请在尾盘收盘前重跑本分析</b>，届时尾盘强度因子生效，结果才反映真实隔夜可操作性。</div>

<section>
  <div class="h2">📊 大盘环境</div>
  <div class="idx-grid">{idx_rows}</div>
  <div style="font-size:12px;color:#9aa7ba;margin-top:10px;">大盘温和偏中性（上证接近平盘、创业板小幅走强），未触发系统性弱势惩罚（−30%）。</div>
</section>

<section>
  <div class="h2">🎯 候选池概览（评分 ≥ 55）</div>
  <div class="kpi">
    <div><div class="n" style="color:#fbbf24">{len(cands)}</div><div class="t">入选标的</div></div>
    <div><div class="n" style="color:#4ade80">{n_buy}</div><div class="t">买入级(≥60)</div></div>
    <div><div class="n" style="color:#94a3b8">{n_strong}</div><div class="t">强信号(≥75)</div></div>
  </div>
  <div style="font-size:12.5px;color:#9aa7ba;">共 113 只候选仅 {len(cands)} 只通过硬过滤+因子阈值，说明盘面整体偏弱、多数标的不满足「涨幅/振幅/换手/量比」组合条件。</div>
</section>

<section>
  <div class="h2">📋 个股因子明细</div>
  {cards}
</section>

<section>
  <div class="h2">💡 隔夜操作建议</div>
  <ul class="advice">
    <li><b>无强信号标的</b>：当前评分最高的为<b>沃森生物（68.5）</b>、古井贡酒（63.7）、圣邦股份（61.7），均属「买入」级而非「强买」级，且尾盘强度未确认。</li>
    <li><b>均线多头普遍良好</b>：4 只候选均站上 MA5/10/20 且呈多头排列，技术面趋势健康，这是最大共性亮点。</li>
    <li><b>泰格医药（58.3，观察）</b>：涨幅 4.04%、振幅高达 8.98% 超出理想区间，波动过大拉低评分，隔夜持仓风险偏高，建议观望。</li>
    <li><b>尾盘是决定性窗口</b>：14:45 后观察上述标的是否出现尾盘拉升、收盘贴近当日高位——只有尾盘强度因子从 0.25 升至 0.6+，隔夜可操作性才真正成立。</li>
    <li><b>仓位建议</b>：当前大盘中性、个股尾盘未确认，以<span style="color:#fbbf24">小仓位试水</span>为主，单标的不超过隔夜总仓的 1/3；严格次日开盘（9:30–10:00）了结，不恋战。</li>
    <li><b>风险提示</b>：隔夜持股本质是博取「隔夜跳空 + 早盘动量」，属概率性策略，<b>不保证盈利</b>；本报告因子为历史统计推断，非投资建议。</li>
  </ul>
</section>

<div class="foot">隔夜持股法 · 自动选股与行情看板 ｜ 数据来自腾讯公开行情接口（qt.gtimg.cn / web.ifzq.gtimg.cn）<br>
本报告仅为模型客观评分展示，不构成任何投资建议。市场有风险，决策需谨慎。</div>
</div></body></html>"""

out_dir = os.path.join(ROOT, "reports")
os.makedirs(out_dir, exist_ok=True)
out_path = os.path.join(out_dir, f"overnight_{d['generated_at'][:10]}.html")
open(out_path, "w", encoding="utf-8").write(html)
print("report ->", out_path)
