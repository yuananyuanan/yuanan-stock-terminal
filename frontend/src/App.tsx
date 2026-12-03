import { useState, useEffect, useCallback } from 'react'
import { useSnapshot, useStockDetail, useBacktest, useWatchlist, useHoldings, useTradeHistory } from './hooks/useData'
import { api } from './services/api'
import CandidateTable from './components/CandidateTable'
import CandidatesCard from './components/CandidatesCard'
import HoldingsCard from './components/HoldingsCard'
import TradeHistoryModal from './components/TradeHistoryModal'
import StockDetailPanel from './components/StockDetailPanel'
import BacktestPanel from './components/BacktestPanel'
import SearchBar from './components/SearchBar'
import IndexCards from './components/IndexCards'
import ToolModal from './components/ToolModal'
import NewsFlowPanel from './components/NewsFlowPanel'

type Tab = 'candidates' | 'sectors' | 'sentiment' | 'backtest' | 'strategies' | 'custom' | 'news'

const TABS: { key: Tab; label: string; beta?: boolean }[] = [
  { key: 'sectors', label: '板块分析' },
  { key: 'sentiment', label: '市场情绪' },
  { key: 'backtest', label: '回测统计' },
  { key: 'strategies', label: '策略管理' },
  { key: 'custom', label: '自定义策略' },
  { key: 'news', label: '新闻流', beta: true },
]

// 代码 → 交易所识别
function getExchange(code: string) {
  const raw = code.replace(/^(sh|sz)/, '')
  if (raw.startsWith('60')) return { cls: 'ex-sh', label: '沪' }
  if (raw.startsWith('688')) return { cls: 'ex-kc', label: '科创' }
  if (raw.startsWith('00')) return { cls: 'ex-sz', label: '深' }
  if (raw.startsWith('300') || raw.startsWith('301')) return { cls: 'ex-cy', label: '创业' }
  if (raw.startsWith('8') || raw.startsWith('4')) return { cls: 'ex-bj', label: '北交' }
  return { cls: 'ex-sz', label: '深' }
}
function stripCode(code: string) { return code.replace(/^(sh|sz)/, '') }

// A股交易时段判定
function getMarketStatus(): { live: boolean; label: string } {
  const now = new Date()
  const day = now.getDay()
  if (day === 0 || day === 6) return { live: false, label: '大A休市中' }
  const t = now.getHours() * 60 + now.getMinutes()
  if (t >= 9 * 60 + 15 && t < 9 * 60 + 25) return { live: true, label: '集合竞价中' }
  if (t >= 9 * 60 + 30 && t < 11 * 60 + 30) return { live: true, label: '大A开盘中' }
  if (t >= 13 * 60 && t < 15 * 60) return { live: true, label: '大A开盘中' }
  return { live: false, label: '大A休市中' }
}

export default function App() {
  const [selectedCode, setSelectedCode] = useState<string | null>(null)
  const [activeTool, setActiveTool] = useState<Tab | null>(null)
  const [showDetail, setShowDetail] = useState(false)
  const [strategyFilter, setStrategyFilter] = useState('all')
  const [now, setNow] = useState(new Date())
  const [holdingsRefreshKey, setHoldingsRefreshKey] = useState(0)
  const [showHistory, setShowHistory] = useState(false)

  // 时钟每秒钟更新
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(t)
  }, [])

  const { data, loading, refresh } = useSnapshot()
  const { detail, refresh: refreshDetail } = useStockDetail(selectedCode)
  const { items: watchlist, add: addWatch, remove: removeWatch } = useWatchlist()
  const { stats: backtestStats, run: runBacktest } = useBacktest()
  const { holdings, loading: holdingsLoading } = useHoldings(holdingsRefreshKey)
  const { records: tradeRecords, loading: historyLoading, fetch: fetchHistory } = useTradeHistory()

  const candidates = data?.candidates || []
  const filtered = strategyFilter === 'all' ? candidates : candidates.filter(c => c.strategy === strategyFilter)
  const strategies = data?.strategies || []

  const onTradeComplete = useCallback(() => {
    setHoldingsRefreshKey(k => k + 1)
  }, [])

  // 本地判定覆盖服务端（更准确、更实时）
  const market = getMarketStatus()
  const isLive = market.live

  const dateStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  const timeStr = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}:${String(now.getSeconds()).padStart(2, '0')}`

  return (
    <>
      {/* ===== SIDEBAR — Logo/标题/状态（紧凑）+ 时间 + 搜索 + 自选股 ===== */}
      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="sidebar-logo">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
              <polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/>
              <polyline points="16 7 22 7 22 13"/>
            </svg>
          </div>
          <div className="sidebar-title-group">
            <div className="sidebar-title">远安看盘</div>
            <div className="sidebar-subtitle">智能选股终端</div>
          </div>
          <div className={`sidebar-status-chip ${isLive ? 'live' : 'closed'}`}>
            <span className="status-dot" />
            {market.label}
          </div>
        </div>

        <SearchBar onSelect={code => { setSelectedCode(code); setShowDetail(true) }} />

        <div className="sidebar-section">
          <div className="sidebar-section-label">
            自选股
            <span style={{ fontFamily: 'monospace', fontWeight: 400 }}>{watchlist.length}</span>
          </div>
        </div>
        <div className="sidebar-watchlist">
          {watchlist.length === 0 ? (
            <div className="empty-state" style={{ padding: '20px 4px', fontSize: 11 }}>使用上方搜索添加自选股<br />或在详情面板点击加入自选</div>
          ) : (
            watchlist.map(w => (
              <div
                key={w.code}
                className={`wl-item ${selectedCode === w.code ? 'active' : ''}`}
                onClick={() => { setSelectedCode(w.code); setShowDetail(true) }}
              >
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div className="wl-name">
                    {w.name || stripCode(w.code)}
                    <span className={`ex-badge ${getExchange(w.code).cls}`}>{getExchange(w.code).label}</span>
                  </div>
                  <div className="wl-code">{stripCode(w.code)}</div>
                </div>
                {w.price > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', justifyContent: 'center', flexShrink: 0, marginLeft: 'auto' }}>
                    <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
                      <span style={{ fontSize: 16, fontWeight: 700, fontVariantNumeric: 'tabular-nums', color: 'var(--text-primary)', lineHeight: 1.2 }}>
                        {w.price.toFixed(2)}
                      </span>
                      <span className={w.pct >= 0 ? 'up' : 'down'} style={{ fontSize: 12, fontWeight: 600 }}>
                        {w.pct >= 0 ? '+' : ''}{w.pct.toFixed(2)}%
                      </span>
                    </div>
                    <span style={{ fontSize: 9, color: 'var(--text-tertiary)', marginTop: 1 }}>
                      {((w as any).amount || 0) >= 10000 ? (((w as any).amount || 0) / 10000).toFixed(2) + '亿' :
                       ((w as any).amount || 0) > 0 ? ((w as any).amount || 0).toFixed(0) + '万' : ''}
                    </span>
                  </div>
                )}
                <button className="wl-remove" onClick={e => { e.stopPropagation(); removeWatch(w.code) }}>×</button>
              </div>
            ))
          )}
        </div>

        <div className="sidebar-footer">
          <span>v2.0</span>
        </div>
      </aside>

      {/* ===== MAIN CONTENT ===== */}
      <div className="main-content">
        {/* 顶栏 */}
        <div className="top-bar">
          <div className="top-bar-left" />
          <div className="top-bar-center">
            <span className="top-bar-date">{dateStr}</span>
            <span className="top-bar-clock">{timeStr}</span>
          </div>
          <div className="top-bar-actions">
            <button className="btn-ghost" onClick={() => api.forceScreen(strategyFilter)}>重选</button>
            <button className="btn-ghost" onClick={async () => {
              const blob = await fetch('/api/export').then(r => r.blob())
              const a = document.createElement('a')
              a.href = URL.createObjectURL(blob)
              a.download = 'candidates.csv'
              a.click()
            }}>导出CSV</button>
          </div>
        </div>

        <div className="content-scroll">
          {/* Index Cards */}
          {data?.indices && Object.keys(data.indices).length > 0 && <IndexCards indices={data.indices} />}

          {/* 工具栏（位于候选池上方；点击工具以弹窗形式打开） */}
          <div className="content-tabs-row">
            <div className="content-tabs">
              {TABS.map(tab => (
                <button
                  key={tab.key}
                  className={`content-tab ${activeTool === tab.key ? 'active' : ''}`}
                  onClick={() => setActiveTool(tab.key)}
                >
                  {tab.label}
                  {tab.beta && <span className="beta-badge">BETA</span>}
                </button>
              ))}
            </div>
          </div>

          {/* 候选池卡片（始终显示） */}
          <CandidatesCard
            candidates={filtered}
            strategies={strategies}
            strategyFilter={strategyFilter}
            onStrategyChange={setStrategyFilter}
            onSelect={code => { setSelectedCode(code); setShowDetail(true) }}
            selectedCode={selectedCode}
            loading={loading}
            onRefresh={refresh}
            onTradeComplete={onTradeComplete}
          />

          {/* 当前持仓卡片（始终显示） */}
          <HoldingsCard
            holdings={holdings}
            onTradeComplete={onTradeComplete}
            onHistoryClick={() => setShowHistory(true)}
            loading={holdingsLoading}
          />

          {/* 工具弹窗 */}
          {activeTool === 'sectors' && data?.sectors && (
            <ToolModal title="板块分析" onClose={() => setActiveTool(null)}>
              <div className="panel-grid">
                {data.sectors.slice(0, 30).map((s: any) => (
                  <div key={s.code} className="panel-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                      <span className="panel-card-name">{s.name}</span>
                      <span className={`panel-card-pct ${s.pct >= 0 ? 'up' : 'down'}`}>
                        {s.pct >= 0 ? '+' : ''}{s.pct?.toFixed(2)}%
                      </span>
                    </div>
                    {s.lead_stock && <div className="panel-card-lead">领涨: {s.lead_stock}</div>}
                  </div>
                ))}
              </div>
            </ToolModal>
          )}

          {activeTool === 'sentiment' && data?.sentiment && (
            <ToolModal title="市场情绪" onClose={() => setActiveTool(null)}>
              <div className="stat-grid">
                <div className="stat-card">
                  <div className="stat-label">上涨家数</div>
                  <div className="stat-value up">{data.sentiment.up_count}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">下跌家数</div>
                  <div className="stat-value down">{data.sentiment.down_count}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">涨停</div>
                  <div className="stat-value" style={{ color: 'var(--up)' }}>{data.sentiment.limit_up_count}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">跌停</div>
                  <div className="stat-value" style={{ color: 'var(--down)' }}>{data.sentiment.limit_down_count}</div>
                </div>
              </div>
            </ToolModal>
          )}

          {activeTool === 'backtest' && (
            <ToolModal title="回测统计" onClose={() => setActiveTool(null)}>
              <BacktestPanel stats={backtestStats} onRun={(p) => runBacktest(p)} strategies={strategies} />
            </ToolModal>
          )}

          {activeTool === 'strategies' && (
            <ToolModal title="策略管理" onClose={() => setActiveTool(null)}>
              <div>
                {strategies.map((s: any) => (
                  <div key={s.name} className="panel-card" style={{ marginBottom: 8 }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 4 }}>
                      <span className="panel-card-name">{s.name}</span>
                      <span style={{ fontSize: 10, padding: '1px 6px', borderRadius: 3, background: 'var(--accent-dim)', color: 'var(--accent)' }}>
                        {s.category}
                      </span>
                    </div>
                    <div className="panel-card-lead">{s.description}</div>
                  </div>
                ))}
                {/* 隔夜策略配置 */}
                <OvernightConfigPanel data={data} />
              </div>
            </ToolModal>
          )}

          {activeTool === 'custom' && (
            <ToolModal title="自定义策略" onClose={() => setActiveTool(null)}>
              <StrategyBuilderPanel />
            </ToolModal>
          )}

          {activeTool === 'news' && (
            <ToolModal onClose={() => setActiveTool(null)}>
              <NewsFlowPanel />
            </ToolModal>
          )}
        </div>
      </div>

      {/* ===== STOCK DETAIL PANEL ===== */}
      <StockDetailPanel
        detail={detail}
        code={selectedCode}
        show={showDetail}
        onClose={() => { setShowDetail(false); setSelectedCode(null) }}
        onAddWatch={(code) => addWatch(code, detail?.name || '')}
        onRefresh={refreshDetail}
      />

      {/* ===== 历史明细弹窗 ===== */}
      <TradeHistoryModal
        show={showHistory}
        onClose={() => setShowHistory(false)}
        records={tradeRecords}
        loading={historyLoading}
        onLoad={fetchHistory}
      />
    </>
  )
}

function StrategyBuilderPanel() {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [conditions, setConditions] = useState([{ factor: 'pct', op: 'gt', value: 2, weight: 1 }])
  const [msg, setMsg] = useState('')

  const factors = [
    { k: 'pct', l: '涨跌幅(%)' }, { k: 'amplitude', l: '振幅(%)' },
    { k: 'turnover', l: '换手率(%)' }, { k: 'volume_ratio', l: '量比' },
    { k: 'float_mv', l: '流通市值(亿)' }, { k: 'rsi', l: 'RSI(14)' },
    { k: 'ma5', l: 'MA5' }, { k: 'ma10', l: 'MA10' }, { k: 'ma20', l: 'MA20' },
  ]
  const ops = ['gt', 'lt', 'gte', 'lte', 'eq']

  const save = async () => {
    if (!name.trim()) { setMsg('请输入名称'); return }
    try {
      await api.addCustomStrategy({ name, description, conditions: conditions.map(c => ({ factor: c.factor, operator: c.op, value: c.value, weight: c.weight })) })
      setMsg('创建成功')
    } catch (e: any) { setMsg(e.message) }
  }

  return (
    <div className="table-wrapper" style={{ padding: 20 }}>
      <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--accent)', marginBottom: 16 }}>创建自定义策略</div>
      <div className="form-group">
        <label className="form-label">策略名称 *</label>
        <input className="form-input" value={name} onChange={e => setName(e.target.value)} placeholder="如：高量比+均线多头" />
      </div>
      <div className="form-group">
        <label className="form-label">描述</label>
        <input className="form-input" value={description} onChange={e => setDescription(e.target.value)} placeholder="策略逻辑简述" />
      </div>
      <div className="form-label" style={{ marginBottom: 8 }}>条件列表</div>
      {conditions.map((c, i) => (
        <div key={i} className="cond-row">
          <select className="form-select" value={c.factor} onChange={e => { const n = [...conditions]; n[i].factor = e.target.value; setConditions(n) }}>
            {factors.map(f => <option key={f.k} value={f.k}>{f.l}</option>)}
          </select>
          <select className="form-select" value={c.op} onChange={e => { const n = [...conditions]; n[i].op = e.target.value; setConditions(n) }}>
            {ops.map(o => <option key={o} value={o}>{o}</option>)}
          </select>
          <input className="form-input" type="number" value={c.value} onChange={e => { const n = [...conditions]; n[i].value = +e.target.value; setConditions(n) }} style={{ width: 80, padding: '6px 8px', fontSize: 12 }} />
          <span style={{ fontSize: 11, color: 'var(--text-tertiary)' }}>权重:</span>
          <input className="form-input" type="number" value={c.weight} onChange={e => { const n = [...conditions]; n[i].weight = +e.target.value; setConditions(n) }} style={{ width: 50, padding: '6px 4px', fontSize: 12 }} min={0} step={0.5} />
          <button onClick={() => setConditions(conditions.filter((_, j) => j !== i))} style={{ background: 'none', border: 'none', color: 'var(--up)', cursor: 'pointer', fontSize: 14 }}>×</button>
        </div>
      ))}
      <button className="btn-ghost" onClick={() => setConditions([...conditions, { factor: 'pct', op: 'gt', value: 0, weight: 1 }])} style={{ marginBottom: 12, fontSize: 11 }}>+ 添加条件</button>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <button className="btn-primary" onClick={save}>保存策略</button>
        {msg && <span style={{ fontSize: 12, color: msg.includes('成功') ? 'var(--down)' : 'var(--up)' }}>{msg}</span>}
      </div>
    </div>
  )
}

// 隔夜策略配置面板
function OvernightConfigPanel({ data }: { data: any }) {
  const [config, setConfig] = useState<any>(null)
  const [msg, setMsg] = useState('')
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    api.config().then((cfg: any) => {
      setConfig(cfg?.overnight || {
        min_score: 60, max_picks: 10, min_float_mv: 50,
        enable_lhb: true, enable_notice: true,
        weights: { late_strength: 30, pct_fit: 15, amplitude_fit: 12, volume_expand: 15, ma_bull: 18, turnover_fit: 10 },
      })
    }).catch(() => {})
  }, [])

  const save = async () => {
    try {
      const full = await api.config()
      await api.updateConfig({ ...full, overnight: config })
      setMsg('保存成功')
      setTimeout(() => setMsg(''), 2000)
    } catch (e: any) {
      setMsg('保存失败: ' + e.message)
    }
  }

  const updateWeight = (key: string, val: number) => {
    setConfig((prev: any) => ({ ...prev, weights: { ...prev?.weights, [key]: val } }))
  }

  if (!config) return null

  const weightLabels: Record<string, string> = {
    late_strength: '尾盘走强', pct_fit: '涨幅适配', amplitude_fit: '振幅适配',
    volume_expand: '放量因子', ma_bull: '均线多头', turnover_fit: '换手适配',
  }

  return (
    <div className="table-wrapper" style={{ padding: 20, marginTop: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}
        onClick={() => setExpanded(!expanded)}>
        <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--accent)' }}>隔夜策略参数配置</span>
        <span style={{ color: 'var(--text-tertiary)', fontSize: 12 }}>{expanded ? '▲' : '▼'}</span>
      </div>

      {expanded && (
        <div style={{ marginTop: 12 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 14 }}>
            <div className="form-group">
              <label className="form-label">最低评分阈值</label>
              <input className="form-input" type="number" value={config.min_score} onChange={e => setConfig((p: any) => ({ ...p, min_score: +e.target.value }))} min={30} max={90} />
            </div>
            <div className="form-group">
              <label className="form-label">最大持仓数量</label>
              <input className="form-input" type="number" value={config.max_picks} onChange={e => setConfig((p: any) => ({ ...p, max_picks: +e.target.value }))} min={3} max={30} />
            </div>
            <div className="form-group">
              <label className="form-label">最低流通市值(亿)</label>
              <input className="form-input" type="number" value={config.min_float_mv} onChange={e => setConfig((p: any) => ({ ...p, min_float_mv: +e.target.value }))} min={10} max={500} />
            </div>
          </div>

          <label className="form-label" style={{ marginBottom: 6 }}>因子权重分配</label>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            {Object.entries(config.weights || {}).map(([k, v]) => (
              <div key={k} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 11, color: 'var(--text-secondary)', width: 70 }}>{weightLabels[k] || k}</span>
                <input className="form-input" type="number" value={v as number} onChange={e => updateWeight(k, +e.target.value)}
                  style={{ width: 60, padding: '4px 8px', fontSize: 12 }} min={0} max={50} />
                <div style={{ flex: 1, height: 4, borderRadius: 2, background: 'var(--cell-bg)', overflow: 'hidden' }}>
                  <div style={{ height: '100%', borderRadius: 2, width: `${(v as number) / 50 * 100}%`, background: 'var(--accent)' }} />
                </div>
              </div>
            ))}
          </div>

          <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 14 }}>
            <button className="btn-primary" onClick={save}>保存配置</button>
            {msg && <span style={{ fontSize: 12, color: msg.includes('成功') ? 'var(--down)' : 'var(--up)' }}>{msg}</span>}
          </div>
        </div>
      )}
    </div>
  )
}
