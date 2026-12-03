import { useEffect, useMemo, useRef, useState, useCallback } from 'react'
import { api, type NewsTopic, type NewsEdge, type NewsItem } from '../services/api'

// ---------- 工具函数 ----------
function hashStr(s: string): number {
  let h = 2166136261
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}
function mulberry32(seed: number) {
  let a = seed
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))

// 真随机不规则形状：基于 id 生成 8 角 border-radius blob
function blobRadius(seed: number): string {
  const r = mulberry32(seed)
  const p = () => Math.round(36 + r() * 34)
  return `${p()}% ${p()}% ${p()}% ${p()}% / ${p()}% ${p()}% ${p()}% ${p()}%`
}

// 将 HH:MM 映射到 0..1（09:00 -> 0, 15:00 -> 1）
function timeFrac(t: string): number {
  const m = t.match(/^(\d{1,2}):(\d{2})$/)
  if (!m) return 0.5
  const mins = parseInt(m[1], 10) * 60 + parseInt(m[2], 10)
  return clamp((mins - 9 * 60) / (6.5 * 60), 0, 1)
}

interface Node {
  id: string
  date: string
  title: string
  score: number
  heat: number
  catalyst: number
  credibility: number
  summary: string
  sectors: string[]
  news: NewsItem[]
  x: number
  y: number
  r: number
  dim: number
  comp: boolean // 该题材所在日期为人工补全（非真实接口拉取）
  blob: string
}

// 布局常量
const COL_W = 215
const PAD_X = 130
const STAGE_H = 900
const TOP = 92
const BOT = 82
const RIGHT_PAD = 220 // 最右日期右侧留白，避免卡片贴边
// 暖金连线色（与泡泡一致）
const LINE_COLOR = '#f5b942'

// 时间轴刻度（09:00–15:00 交易时段）
const TL_TICKS = [9, 10, 11, 12, 13, 14, 15]

export default function NewsFlowPanel() {
  const [data, setData] = useState<{ dates: string[]; topics: NewsTopic[]; edges: NewsEdge[]; dateMeta?: Record<string, { source: string; complemented: boolean }> } | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [syncing, setSyncing] = useState(false)

  const [selected, setSelected] = useState<{ topic: NewsTopic; item: NewsItem; nid: string } | null>(null)
  const [browseIdx, setBrowseIdx] = useState(0)
  const [browsing, setBrowsing] = useState(false)
  const [highlightLogic, setHighlightLogic] = useState(false)
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [clickedId, setClickedId] = useState<string | null>(null) // 点击确认的题材
  const [expandAll, setExpandAll] = useState(false) // 点击泡泡后展开所有卡片

  // 题材关联个股（新闻 → A 股桥梁）
  const [topicStocks, setTopicStocks] = useState<{ code: string; name: string; industry: string }[] | null>(null)
  const [tsLoading, setTsLoading] = useState(false)
  const newsListRef = useRef<HTMLDivElement>(null)

  // 拉取数据
  useEffect(() => {
    let alive = true
    setLoading(true)
    api.newsTopics().then(d => { if (alive) { setData(d); setLoading(false) } })
      .catch(e => { if (alive) { setError(String(e)); setLoading(false) } })
    return () => { alive = false }
  }, [reloadKey])

  // 布局
  const layout = useMemo(() => {
    if (!data) return null
    const dates = data.dates
    const diOf: Record<string, number> = {}
    dates.forEach((d, i) => (diOf[d] = i))
    const stageW = PAD_X * 2 + COL_W * Math.max(0, dates.length - 1) + RIGHT_PAD
    const usable = STAGE_H - TOP - BOT
    const nodes: Node[] = []
    const byDate: NewsTopic[][] = dates.map(d => data.topics.filter(t => t.date === d).slice().sort((a, b) => b.score - a.score))
    byDate.forEach((list, di) => {
      const n = list.length
      const trackH = usable / Math.max(n, 1)
      list.forEach((t, ri) => {
        const rng = mulberry32(hashStr(t.id))
        const r = 26 + (t.score / 100) * 20
        const daysAgo = (dates.length - 1) - di
        const comp = !!data.dateMeta?.[t.date]?.complemented
        // 人工补全日期：整体再降亮度，让真实脉络更突出
        const dim = comp ? clamp((1 - 0.20 * daysAgo) * 0.8, 0.28, 0.5) : clamp(1 - 0.20 * daysAgo, 0.45, 1)
        const x = PAD_X + COL_W * di + (rng() - 0.5) * 16
        const jitterY = (rng() - 0.5) * Math.min(trackH * 0.28, 22)
        const y = TOP + trackH * (ri + 0.5) + jitterY
        nodes.push({
          id: t.id, date: t.date, title: t.title, score: t.score,
          heat: t.heat, catalyst: t.catalyst, credibility: t.credibility,
          summary: t.summary, sectors: t.sectors, news: t.news,
          x, y, r, dim, comp, blob: blobRadius(hashStr(t.id)),
        })
      })
    })
    return { dates, diOf, stageW, nodes, edges: data.edges }
  }, [data])

  const nodeById = useMemo(() => {
    const m: Record<string, Node> = {}
    layout?.nodes.forEach(n => (m[n.id] = n))
    return m
  }, [layout])

  // 与点击/选中节点相关的整条时间线（跨日连接链）
  const litEdges = useMemo(() => {
    if (!layout) return new Set<string>()
    const center = clickedId || selected?.topic.id
    if (!center) return new Set<string>()
    const set = new Set<string>()
    layout.edges.forEach((e, i) => {
      if (e.from === center || e.to === center) set.add(String(i))
    })
    return set
  }, [clickedId, selected, layout])

  // 新闻时间轴平铺（逐条浏览）
  const flatNews = useMemo(() => {
    if (!data) return []
    const out: { nid: string; topic: NewsTopic; item: NewsItem }[] = []
    data.topics.forEach(t => t.news.forEach((it, i) => out.push({ nid: `${t.id}__${i}`, topic: t, item: it })))
    out.sort((a, b) => (a.topic.date + a.item.time).localeCompare(b.topic.date + b.item.time))
    return out
  }, [data])

  // 题材 → 相关 A 股个股（弹窗打开/切换题材时拉取）
  useEffect(() => {
    if (!selected) { setTopicStocks(null); return }
    const t = selected.topic.title
    let alive = true
    setTsLoading(true)
    api.newsTopicStocks(t).then(r => { if (alive) { setTopicStocks(r.stocks); setTsLoading(false) } })
      .catch(() => { if (alive) { setTopicStocks([]); setTsLoading(false) } })
    return () => { alive = false }
  }, [selected?.topic.title])

  // 逐条浏览时，自动滚动新闻列表到当前高亮行
  useEffect(() => {
    if (!selected || !newsListRef.current) return
    const el = newsListRef.current.querySelector(`[data-nid="${selected.nid}"]`)
    if (el) (el as HTMLElement).scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [selected?.nid])

  // ---------- 弹性拖拽 + 渲染循环 ----------
  const stageRef = useRef<HTMLDivElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const posRef = useRef<Record<string, { x: number; y: number; tx: number; ty: number; vx: number; vy: number }>>({})
  const baseRef = useRef<Record<string, { x: number; y: number }>>({})
  const divRef = useRef<Record<string, HTMLDivElement | null>>({})
  const lineRef = useRef<(SVGLineElement | null)[]>([])
  const draggingRef = useRef<string | null>(null)
  const grabRef = useRef({ x: 0, y: 0 })

  // 进入时自动滚动到最新一天（最右侧）
  useEffect(() => {
    if (scrollRef.current && layout) {
      const el = scrollRef.current
      requestAnimationFrame(() => { el.scrollLeft = el.scrollWidth })
    }
  }, [layout])

  useEffect(() => {
    if (!layout) return
    layout.nodes.forEach(n => {
      const p = posRef.current[n.id] || { x: n.x, y: n.y, tx: n.x, ty: n.y, vx: 0, vy: 0 }
      p.x = n.x; p.y = n.y; p.tx = n.x; p.ty = n.y; p.vx = 0; p.vy = 0
      posRef.current[n.id] = p
      baseRef.current[n.id] = { x: n.x, y: n.y }
    })
    let raf = 0
    const tick = () => {
      layout.nodes.forEach(n => {
        const p = posRef.current[n.id]
        if (!p) return
        if (draggingRef.current !== n.id) {
          const b = baseRef.current[n.id]
          p.tx = b.x; p.ty = b.y
        }
        const k = 0.16, damp = 0.74
        p.vx += (p.tx - p.x) * k; p.vy += (p.ty - p.y) * k
        p.vx *= damp; p.vy *= damp
        p.x += p.vx; p.y += p.vy
        const el = divRef.current[n.id]
        if (el) el.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -50%)`
      })
      layout.edges.forEach((e, ei) => {
        const a = posRef.current[e.from], b = posRef.current[e.to]
        const l = lineRef.current[ei]
        if (a && b && l) {
          l.setAttribute('x1', String(a.x)); l.setAttribute('y1', String(a.y))
          l.setAttribute('x2', String(b.x)); l.setAttribute('y2', String(b.y))
        }
      })
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [layout])

  const onPointerDown = useCallback((e: React.PointerEvent, id: string) => {
    e.preventDefault()
    draggingRef.current = id
    const stage = stageRef.current!
    const rect = stage.getBoundingClientRect()
    const p = posRef.current[id]
    grabRef.current = { x: e.clientX - rect.left - p.x, y: e.clientY - rect.top - p.y }
    const move = (ev: PointerEvent) => {
      const pp = posRef.current[id]
      if (!pp) return
      pp.tx = ev.clientX - rect.left - grabRef.current.x
      pp.ty = ev.clientY - rect.top - grabRef.current.y
    }
    const up = () => {
      draggingRef.current = null
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }, [])

  // 点击泡泡：确认选中，亮起整条时间线 + 展开所有气泡的卡片
  const onBubbleClick = useCallback((n: Node) => {
    setClickedId(n.id)
    setExpandAll(true)
    if (n.news[0]) openNewsSilent(n as unknown as NewsTopic, n.news[0], 0)
  }, [])

  const openNewsSilent = useCallback((topic: NewsTopic, item: NewsItem, idx: number) => {
    setSelected({ topic, item, nid: `${topic.id}__${idx}` })
  }, [])

  const openNews = useCallback((topic: NewsTopic, item: NewsItem, idx: number) => {
    setSelected({ topic, item, nid: `${topic.id}__${idx}` })
  }, [])

  const stepBrowse = (dir: number) => {
    if (!flatNews.length) return
    const next = (browseIdx + dir + flatNews.length) % flatNews.length
    setBrowseIdx(next)
    const f = flatNews[next]
    const gi = f.topic.news.indexOf(f.item)
    openNews(f.topic, f.item, gi)
  }

  // 刷新：先抓取真实新闻数据，再重拉视图
  const handleRefresh = useCallback(async () => {
    setSyncing(true)
    try {
      await api.newsSync()
    } catch (e) {
      // 抓取失败不阻断：仍重拉已落盘的数据
      console.warn('news sync failed, fallback to reload:', e)
    } finally {
      setSyncing(false)
      setClickedId(null)
      setExpandAll(false)
      setSelected(null)
      setHoveredId(null)
      setReloadKey(k => k + 1)
    }
  }, [])

  if (loading) return <div className="nf-loading">加载资讯题材星链…</div>
  if (error) return <div className="nf-loading">数据加载失败：{error}</div>
  if (!layout) return null

  const stageW = layout.stageW

  return (
    <div className="nf-root">
      {/* 控制栏 */}
      <div className="nf-controls">
        <div className="nf-title">
          <span className="nf-title-main">资讯题材星链</span>
          <span className="beta-badge">BETA</span>
        </div>
        <div className="nf-ctrl-right">
          <button className="nf-btn" onClick={() => setBrowsing(v => !v)} title="沿时间轴逐条浏览新闻">
            {browsing ? '■ 停止浏览' : '▸ 逐条浏览'}
          </button>
          <button className="nf-btn" onClick={() => setHighlightLogic(v => !v)}>
            {highlightLogic ? '● 逻辑线:开' : '○ 逻辑线:关'}
          </button>
          <button className="nf-btn" onClick={handleRefresh} disabled={syncing} title="从真实财经新闻源立即抓取并刷新">
            {syncing ? '⟳ 抓取中…' : '↻ 实时刷新'}
          </button>
        </div>
      </div>

      {/* 图例 */}
      <div className="nf-legend">
        <span>气泡越大 = 题材越重要</span>
        <span>历史越久越淡</span>
        <span>悬停预览 · 点击展开全部卡片 + 点亮时间线</span>
        <span>金色流动线 = 题材跨日演进</span>
      </div>

      {/* 逐条浏览进度 */}
      {browsing && (
        <div className="nf-browse-bar">
          <button className="nf-btn" onClick={() => stepBrowse(-1)}>◀</button>
          <span className="nf-browse-info">
            {flatNews[browseIdx]?.item.time} · {flatNews[browseIdx]?.topic.title}（{browseIdx + 1}/{flatNews.length}）
          </span>
          <button className="nf-btn" onClick={() => stepBrowse(1)}>▶</button>
        </div>
      )}

      {/* 画布（横向滚动，进入自动滚到最新一天） */}
      <div className="nf-stage-scroll" ref={scrollRef}>
        <div className="nf-stage" ref={stageRef} style={{ width: stageW, height: STAGE_H }}>
          {/* 日期列标签 */}
          {layout.dates.map((d, di) => {
            const daysAgo = (layout.dates.length - 1) - di
            const label = daysAgo === 0 ? '今日' : daysAgo === 1 ? '昨日' : d
            const isNewest = di === layout.dates.length - 1
            const meta = data?.dateMeta?.[d]
            const complemented = meta?.complemented
            return (
              <div key={d} className={`nf-date-label ${isNewest ? 'newest' : ''} ${complemented ? 'complemented' : ''}`} style={{ left: PAD_X + COL_W * di }}>
                <span className="nf-date-d">{d.slice(5)}</span>
                <span className="nf-date-tag">{label}</span>
                {complemented && <span className="nf-date-comp" title="人工补全的脉络数据（非真实接口拉取），仅供叙事参考">补全</span>}
              </div>
            )
          })}

          {/* SVG：暖金流动时间线 */}
          <svg className="nf-svg" width={stageW} height={STAGE_H}>
            <g>
              {layout.edges.map((e, ei) => {
                const a = nodeById[e.from], b = nodeById[e.to]
                if (!a || !b) return null
                const dim = e.type === 'cross-date' ? Math.min(a.dim, b.dim) : a.dim
                const lit = litEdges.has(String(ei))
                const logicOn = highlightLogic && e.type === 'cross-date'
                const w = lit ? 4.2 : logicOn ? 2.6 : 2.0
                const op = lit ? 1 : logicOn ? 0.8 : 0.45
                return (
                  <line key={`ln-${ei}`} ref={el => (lineRef.current[ei] = el)}
                    x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                    stroke={LINE_COLOR}
                    strokeOpacity={dim * op}
                    strokeWidth={w} strokeLinecap="round" />
                )
              })}
            </g>
          </svg>

          {/* 泡泡层：z-index 低于卡片层 */}
          <div className="nf-bubbles-layer">
            {layout.nodes.map(n => {
              const isClicked = clickedId === n.id || selected?.topic.id === n.id
              const isHover = hoveredId === n.id
              const lit = isClicked
              return (
                <div key={n.id}>
                  <div
                    ref={el => (divRef.current[n.id] = el)}
                    className="nf-bubble-pos"
                    style={{ transform: `translate(${n.x}px, ${n.y}px) translate(-50%, -50%)` }}
                    onMouseEnter={() => setHoveredId(n.id)}
                    onMouseLeave={() => setHoveredId(null)}
                    onClick={() => onBubbleClick(n)}
                  >
                    <div
                      className={`nf-bubble ${n.comp ? 'comp' : ''} ${isHover ? 'hover' : ''} ${lit ? 'lit' : ''}`}
                      style={{
                        width: n.r * 2, height: n.r * 2,
                        borderRadius: n.blob,
                        opacity: n.dim,
                        animationDelay: `${(hashStr(n.id) % 30) / 10}s`,
                      }}
                      onPointerDown={e => onPointerDown(e, n.id)}
                    >
                      <span className="nf-bubble-title">{n.title}</span>
                      <span className="nf-bubble-score">{n.score}</span>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>

          {/* 事件卡片层：在所有泡泡之上 */}
          <div className="nf-cards-layer">
            {layout.nodes.map(n => {
              const isClicked = clickedId === n.id || selected?.topic.id === n.id
              const isHover = hoveredId === n.id
              const visible = isHover || isClicked || expandAll
              if (!visible) return null
              // 卡片默认放泡泡右下方；若靠近右边界则放左下方
              const nearRight = n.x > stageW - 260
              const cardX = nearRight ? n.x - n.r - 170 : n.x + n.r + 18
              const cardY = n.y - n.r
              return (
                <div
                  key={`card-${n.id}`}
                  className="nf-news-card"
                  style={{ left: cardX, top: cardY }}
                  onMouseEnter={() => setHoveredId(n.id)}
                  onMouseLeave={() => setHoveredId(null)}
                >
                  <div className="nf-news-card-head">
                    <span>{n.title}</span>
                    <span className="nf-news-card-count">{n.news.length} 条</span>
                  </div>
                  <div className="nf-news-card-list">
                    {n.news.map((it, i) => {
                      const isSel = selected?.nid === `${n.id}__${i}`
                      const cred = (it as any).cred ?? 0
                      const summ = (it as any).summary ?? it.title
                      return (
                        <button
                          key={`${n.id}__${i}`}
                          className={`nf-news-card-row ${isSel ? 'sel' : ''}`}
                          title={`${it.time} ${it.title}（${it.source}）`}
                          onClick={(e) => { e.stopPropagation(); openNews(nodeById[n.id] as any, it, i) }}
                        >
                          <div className="nf-news-card-row-head">
                            <span className="nf-news-card-time">{it.time}</span>
                            <span className={`nf-cred-badge cred-${cred >= 85 ? 'hi' : cred >= 70 ? 'mid' : 'lo'}`}>
                              可信 {cred}
                            </span>
                          </div>
                          <span className="nf-news-card-tt">{it.title}</span>
                          <span className="nf-news-card-sum">{summ}</span>
                        </button>
                      )
                    })}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* 详情弹窗：最大化 + 时间轴可视化 + 完整新闻列表 */}
      {selected && (
        <div className="nf-popup-mask" onClick={() => setSelected(null)}>
          <div className="nf-popup" onClick={e => e.stopPropagation()}>
            <button className="nf-popup-close" onClick={() => setSelected(null)}>×</button>

            <div className="nf-popup-header">
              <div className="nf-popup-titlerow">
                <h2 className="nf-popup-title">{selected.topic.title}</h2>
                <span className="nf-popup-score" title="题材综合评分">{selected.topic.score}</span>
              </div>
              <div className="nf-popup-sub">
                {selected.topic.date} · 共 {selected.topic.news.length} 条资讯 · 时间分布 09:00–15:00
              </div>
            </div>

            <div className="nf-popup-body">
              {/* 左栏：评分 + 时间轴 + 摘要 + 题材标签 */}
              <div className="nf-popup-left">
                <div className="nf-popup-bars">
                  <Bar label="热度" v={selected.topic.heat} />
                  <Bar label="催化" v={selected.topic.catalyst} />
                  <Bar label="可信" v={selected.topic.credibility} />
                </div>

                {/* 时间轴：新闻在交易时段内的发布时点分布，不同时间一目了然 */}
                <div className="nf-popup-timeline">
                  <div className="nf-tl-axis">
                    {TL_TICKS.map((h) => (
                      <span key={h} className="nf-tl-tick" style={{ left: `${timeFrac(`${h}:00`) * 100}%` }}>{h}:00</span>
                    ))}
                  </div>
                  <div className="nf-tl-track">
                    {(selected.topic.news as NewsItem[]).map((it, i) => (
                      <span
                        key={i}
                        className={`nf-tl-dot ${selected.nid === `${selected.topic.id}__${i}` ? 'sel' : ''}`}
                        style={{ left: `${timeFrac(it.time) * 100}%` }}
                        title={`${it.time} ${it.title}`}
                      />
                    ))}
                  </div>
                </div>

                <div className="nf-popup-summary">{selected.topic.summary}</div>
                <div className="nf-popup-sectors">
                  {selected.topic.sectors.map((s: string) => <span key={s} className="nf-chip">{s}</span>)}
                </div>

                {/* 题材关联个股（新闻 → A 股桥梁） */}
                <div className="nf-popup-stocks">
                  <div className="nf-popup-stocks-head">
                    相关个股{tsLoading ? ' · 加载中…' : topicStocks ? ` · ${topicStocks.length}` : ''}
                  </div>
                  {!tsLoading && topicStocks && topicStocks.length === 0 && (
                    <div className="nf-popup-stocks-hint">暂无匹配 A 股个股（需后端加载行业映射）</div>
                  )}
                  {!tsLoading && topicStocks && topicStocks.length > 0 && (
                    <div className="nf-popup-stocks-list">
                      {topicStocks.map(s => (
                        <div key={s.code} className="nf-stock-row" title={`${s.name}（${s.industry}）`}>
                          <span className="nf-stock-code">{s.code}</span>
                          <span className="nf-stock-name">{s.name}</span>
                          <span className="nf-stock-ind">{s.industry}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {/* 右栏：完整新闻列表（按发布时间排序） */}
                <div className="nf-popup-right">
                <div className="nf-popup-right-head">全部资讯 · 按发布时间排序</div>
                <div className="nf-popup-news" ref={newsListRef}>
                  {(selected.topic.news as NewsItem[]).map((it, i) => ({ it, i }))
                    .sort((a, b) => a.it.time.localeCompare(b.it.time))
                    .map(({ it, i }) => {
                      const cred = (it as any).cred ?? 0
                      const summ = (it as any).summary ?? it.title
                      const isSel = selected.nid === `${selected.topic.id}__${i}`
                      return (
                        <div key={i} data-nid={`${selected.topic.id}__${i}`} className={`nf-news-row ${isSel ? 'sel' : ''}`}>
                          <div className="nf-news-row-head">
                            <span className="nf-news-time">{it.time}</span>
                            <span className={`nf-cred-badge cred-${cred >= 85 ? 'hi' : cred >= 70 ? 'mid' : 'lo'}`}>可信 {cred}</span>
                            <span className={`nf-sent nf-sent-${it.sentiment}`}>
                              {it.sentiment === 'pos' ? '利好' : it.sentiment === 'neg' ? '利空' : '中性'}
                            </span>
                          </div>
                          <div className="nf-news-tt">{it.title}</div>
                          <div className="nf-news-sum">{summ}</div>
                          <div className="nf-news-src">来源：{it.source}</div>
                        </div>
                      )
                    })}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function Bar({ label, v }: { label: string; v: number }) {
  return (
    <div className="nf-bar-row">
      <span className="nf-bar-label">{label}</span>
      <div className="nf-bar-track"><div className="nf-bar-fill" style={{ width: `${v}%` }} /></div>
      <span className="nf-bar-val">{v}</span>
    </div>
  )
}
