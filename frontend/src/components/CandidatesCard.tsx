import { useState } from 'react'
import type { Candidate } from '../types'
import BuySellPanel from './BuySellPanel'
import { api } from '../services/api'

interface CandidatesCardProps {
  candidates: Candidate[]
  strategies: { name: string; description: string; category: string; params: Record<string, unknown> }[]
  strategyFilter: string
  onStrategyChange: (val: string) => void
  onSelect: (code: string) => void
  selectedCode: string | null
  loading: boolean
  onRefresh: () => void
  onTradeComplete: () => void
}

// 分类映射
const CATEGORY_LABELS: Record<string, string> = {
  momentum: '动量',
  trend: '趋势',
  volume: '量能',
  pattern: '形态',
  composite: '综合',
}

const CATEGORY_CHIPS = [
  { key: 'all', label: '全部' },
  { key: 'momentum', label: '动量类' },
  { key: 'trend', label: '趋势类' },
  { key: 'volume', label: '量能类' },
]

const SIGNAL_LABELS: Record<string, { label: string; cls: string }> = {
  strong_buy: { label: '强烈买入', cls: '#f43f5e' },
  buy: { label: '买入', cls: '#fb923c' },
  watch: { label: '关注', cls: '#fbbf24' },
  weak: { label: '弱', cls: '#6b7280' },
}

function getExchange(code: string): string {
  const clean = code.replace(/^(sh|sz)/, '')
  if (clean.startsWith('6') || clean.startsWith('9')) return 'sh'
  if (clean.startsWith('8') || clean.startsWith('4')) return 'bj'
  return 'sz'
}

export default function CandidatesCard({
  candidates, strategies, strategyFilter, onStrategyChange,
  onSelect, selectedCode, loading, onRefresh, onTradeComplete,
}: CandidatesCardProps) {
  const [buyTarget, setBuyTarget] = useState<Candidate | null>(null)
  const [buying, setBuying] = useState(false)
  const [categoryFilter, setCategoryFilter] = useState('all')

  // 根据分类筛选策略，再过滤候选
  const categoryFiltered = (() => {
    if (categoryFilter === 'all') return candidates
    const catStrategies = strategies.filter(s => s.category === categoryFilter).map(s => s.name)
    return candidates.filter(c => catStrategies.includes(c.strategy))
  })()

  const handleBuy = async (price: number, shares: number) => {
    if (!buyTarget) return
    setBuying(true)
    try {
      await api.buyStock(buyTarget.code, buyTarget.name, price, shares)
      setBuyTarget(null)
      onTradeComplete()
    } catch (e: any) {
      throw new Error(e.message || '买入失败')
    } finally {
      setBuying(false)
    }
  }

  // 计算涨跌停价格 (A股 ±10%，科创/创业 ±20%)
  const getLimitPrices = (code: string, price: number) => {
    const clean = code.replace(/^(sh|sz)/, '')
    const rate = clean.startsWith('688') || clean.startsWith('300') ? 0.20 : 0.10
    const prevClose = price / (1 + 0.01) // 估算昨收
    return {
      limit_up: Math.round(prevClose * (1 + rate) * 100) / 100,
      limit_down: Math.round(prevClose * (1 - rate) * 100) / 100,
    }
  }

  return (
    <div className="card" style={{ marginBottom: 16 }}>
      {/* 头部：标题 + 策略选择器 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <h3 style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary, #fff)', margin: 0 }}>
          候选池
          <span style={{ fontSize: 11, color: 'var(--text-tertiary, #888)', fontWeight: 400, marginLeft: 8 }}>
            {categoryFilter === 'all' ? `共 ${candidates.length} 只` : `命中 ${categoryFiltered.length}/${candidates.length} 只`}
          </span>
        </h3>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select
            value={strategyFilter}
            onChange={e => onStrategyChange(e.target.value)}
            style={{
              background: 'var(--btn-ghost-bg, rgba(255,255,255,0.04))',
              border: '1px solid var(--border, rgba(255,255,255,0.08))',
              borderRadius: 6, padding: '4px 10px', fontSize: 11,
              color: 'var(--text-secondary, #aaa)', outline: 'none',
              cursor: 'pointer',
            }}
          >
            <option value="all">全部策略</option>
            {strategies.map(s => (
              <option key={s.name} value={s.name}>{s.name}</option>
            ))}
          </select>
          <button onClick={async () => { await api.forceScreen(); onRefresh() }} className="btn-ghost" style={{ fontSize: 11, padding: '4px 10px' }}>
            刷新
          </button>
        </div>
      </div>

      {/* 分类筛选 Chips */}
      <div style={{ display: 'flex', gap: 6, marginBottom: 10 }}>
        {CATEGORY_CHIPS.map(chip => (
          <button
            key={chip.key}
            onClick={() => setCategoryFilter(chip.key)}
            style={{
              padding: '3px 10px', borderRadius: 12, border: 'none',
              background: categoryFilter === chip.key ? 'var(--accent, #fbbf24)' : 'var(--cell-bg, rgba(255,255,255,0.04))',
              color: categoryFilter === chip.key ? '#000' : 'var(--text-secondary, #aaa)',
              fontSize: 11, fontWeight: 500, cursor: 'pointer',
              transition: 'all 0.15s',
            }}
          >
            {chip.label}
          </button>
        ))}
      </div>

      {/* 候选列表 */}
      {loading ? (
        <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-tertiary, #888)', fontSize: 12 }}>
          加载中...
        </div>
      ) : categoryFiltered.length === 0 ? (
        <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-tertiary, #888)', fontSize: 12 }}>
          {strategyFilter === 'all' ? '暂无候选标的' : '该策略暂无候选'}
        </div>
      ) : (
        <div style={{ maxHeight: 460, overflowY: 'auto', paddingRight: 4 }}>
          {categoryFiltered.map((c, i) => {
            const isSelected = selectedCode === c.code
            const signalInfo = SIGNAL_LABELS[c.signal] || SIGNAL_LABELS.weak
            const scoreColor = c.score >= 75 ? '#f43f5e' : c.score >= 60 ? '#fb923c' : c.score >= 45 ? '#fbbf24' : '#6b7280'
            const ex = getExchange(c.code)
            const limits = getLimitPrices(c.code, c.price)

            return (
              <div key={c.code}>
                <div
                  onClick={() => onSelect(c.code)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 8, padding: '8px 10px',
                    borderRadius: 8,
                    background: isSelected ? 'rgba(251,191,36,0.08)' : 'transparent',
                    cursor: 'pointer',
                    transition: 'background 0.15s',
                  }}
                >
                  {/* 排名 */}
                  <span style={{
                    width: 22, height: 22, fontSize: 10, fontWeight: 700,
                    borderRadius: 4, display: 'flex', alignItems: 'center', justifyContent: 'center',
                    color: i < 3 ? '#fff' : 'var(--text-secondary, #aaa)',
                    background: i === 0 ? '#fbbf24' : i === 1 ? '#94a3b8' : i === 2 ? '#d97706' : 'transparent',
                  }}>
                    {i + 1}
                  </span>

                  {/* 名称 + 代码 */}
                  <div style={{ flex: '0 0 auto', minWidth: 72 }}>
                    <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--text-primary, #fff)' }}>{c.name}</div>
                    <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)', fontFamily: 'monospace' }}>
                      {c.code.replace(/^(sh|sz)/, '')}
                      <span className={`ex-${ex}`} style={{ marginLeft: 4, fontSize: 9 }}>
                        {ex === 'sh' ? '沪' : ex === 'bj' ? '北' : '深'}
                      </span>
                    </div>
                  </div>

                  {/* 价格 */}
                  <div style={{ flex: '0 0 auto', textAlign: 'right', minWidth: 48 }}>
                    <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--text-primary, #fff)', fontFamily: 'monospace' }}>
                      ¥{c.price?.toFixed(2) ?? '--'}
                    </div>
                  </div>

                  {/* 涨跌幅 */}
                  <div style={{ flex: '0 0 auto', textAlign: 'right', minWidth: 52 }}>
                    <span style={{
                      fontSize: 12, fontWeight: 600, fontFamily: 'monospace',
                      color: (c.pct ?? 0) >= 0 ? '#f43f5e' : '#22c55e',
                    }}>
                      {(c.pct ?? 0) >= 0 ? '+' : ''}{c.pct?.toFixed(2) ?? '0.00'}%
                    </span>
                  </div>

                  {/* 评分 */}
                  <div style={{ flex: 1, minWidth: 60 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                      <div style={{
                        flex: 1, height: 4, borderRadius: 2,
                        background: 'var(--cell-bg, rgba(255,255,255,0.04))',
                        overflow: 'hidden',
                      }}>
                        <div style={{
                          height: '100%', borderRadius: 2,
                          width: `${Math.min(100, c.score || 0)}%`,
                          background: scoreColor,
                        }} />
                      </div>
                      <span style={{ fontSize: 11, fontWeight: 600, color: scoreColor, minWidth: 24, textAlign: 'right' }}>
                        {c.score?.toFixed(0) || '-'}
                      </span>
                    </div>
                  </div>

                  {/* 信号 */}
                  <span style={{
                    fontSize: 10, padding: '1px 6px', borderRadius: 4, fontWeight: 500,
                    color: signalInfo.cls, background: `${signalInfo.cls}15`,
                    whiteSpace: 'nowrap',
                  }}>
                    {signalInfo.label}
                  </span>

                  {/* 触发条件 */}
                  {(c as any).trigger_condition && (
                    <span style={{ fontSize: 10, color: 'var(--text-tertiary, #888)', whiteSpace: 'nowrap', maxWidth: 80, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {(c as any).trigger_condition}
                    </span>
                  )}

                  {/* 买入按钮 */}
                  <button
                    onClick={e => { e.stopPropagation(); setBuyTarget(c) }}
                    style={{
                      padding: '3px 10px', borderRadius: 6, border: 'none',
                      background: '#f43f5e', color: '#fff', fontSize: 11, fontWeight: 600,
                      cursor: 'pointer', whiteSpace: 'nowrap',
                    }}
                  >
                    买入
                  </button>
                </div>

                {/* 买入浮层 */}
                {buyTarget?.code === c.code && (
                  <div style={{ padding: '0 10px' }}>
                    <BuySellPanel
                      mode="buy"
                      stock={{
                        code: c.code,
                        name: c.name,
                        price: c.price,
                        ...limits,
                      }}
                      onConfirm={handleBuy}
                      onCancel={() => setBuyTarget(null)}
                      loading={buying}
                    />
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
