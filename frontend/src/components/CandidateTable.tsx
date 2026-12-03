import type { Candidate } from '../types'

// 交易所识别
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

interface Props {
  candidates: Candidate[]
  onSelect: (code: string) => void
  selectedCode: string | null
  loading: boolean
}

const COLUMNS = [
  { key: 'rank', label: '排名', w: 44 },
  { key: 'name', label: '名称', w: undefined },
  { key: 'code', label: '代码', w: 70 },
  { key: 'price', label: '现价', w: 90 },
  { key: 'pct', label: '涨跌幅', w: 80 },
  { key: 'amplitude', label: '振幅', w: 60 },
  { key: 'turnover', label: '换手', w: 60 },
  { key: 'volume_ratio', label: '量比', w: 55 },
  { key: 'float_mv', label: '流通市值', w: 90 },
  { key: 'score', label: '评分', w: 100 },
  { key: 'signal', label: '信号', w: 80 },
]

export default function CandidateTable({ candidates, onSelect, selectedCode, loading }: Props) {
  if (loading && candidates.length === 0) {
    return <div className="table-wrapper"><div className="empty-state">加载中...</div></div>
  }
  if (candidates.length === 0) {
    return (
      <div className="table-wrapper">
        <div className="empty-state">暂无候选标的</div>
        <div className="empty-state" style={{ fontSize: 11, color: 'var(--text-disabled)', marginTop: 0 }}>点击顶部重选按钮获取最新选股结果</div>
      </div>
    )
  }

  const rankClass = (i: number) => {
    if (i === 0) return 'rank-gold'
    if (i === 1) return 'rank-silver'
    if (i === 2) return 'rank-bronze'
    return ''
  }
  const rankEmoji = (i: number) => {
    return i + 1
  }
  const signalClass = (s: string) => {
    if (s === 'strong_buy') return 'signal-strong'
    if (s === 'buy') return 'signal-buy'
    if (s === 'watch') return 'signal-watch'
    return 'signal-weak'
  }
  const signalLabel = (s: string) => {
    if (s === 'strong_buy') return '强烈买入'
    if (s === 'buy') return '买入'
    if (s === 'watch') return '关注'
    return '弱'
  }

  return (
    <div className="table-wrapper">
      <div className="table-toolbar">
        <div className="table-toolbar-left">
          共 {candidates.length} 只候选
        </div>
        <div className="table-toolbar-right">
          点击行查看详情
        </div>
      </div>
      <div style={{ overflowX: 'auto' }}>
        <table className="stock-table">
          <thead>
            <tr>
              {COLUMNS.map(col => (
                <th key={col.key} style={col.w ? { width: col.w } : {}}>
                  {col.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {candidates.map((c, i) => (
              <tr
                key={c.code}
                onClick={() => onSelect(c.code)}
                style={c.code === selectedCode ? { background: 'rgba(251,191,36,0.08)' } : {}}
              >
                <td>
                  <span className={`rank-badge ${rankClass(i)}`}>{rankEmoji(i)}</span>
                </td>
                <td>
                  <div style={{ fontWeight: 600, fontSize: 12 }}>
                    {c.name}
                    <span className={`ex-badge ${getExchange(c.code).cls}`}>{getExchange(c.code).label}</span>
                  </div>
                  <div style={{ fontSize: 10, color: 'var(--text-tertiary)', marginTop: 1 }}>{stripCode(c.code)}</div>
                </td>
                <td style={{ fontSize: 10, color: 'var(--text-tertiary)', textAlign: 'right', paddingRight: 12 }}>
                  {stripCode(c.code)}
                </td>
                <td style={{ textAlign: 'right', fontWeight: 600, paddingRight: 12 }}>
                  {c.price?.toFixed(2)}
                </td>
                <td style={{ textAlign: 'right', fontWeight: 600, paddingRight: 12 }}>
                  <span className={c.pct >= 0 ? 'up' : 'down'}>
                    {c.pct >= 0 ? '+' : ''}{c.pct?.toFixed(2)}%
                  </span>
                </td>
                <td style={{ textAlign: 'right', color: 'var(--text-secondary)', paddingRight: 12 }}>
                  {c.amplitude?.toFixed(2)}%
                </td>
                <td style={{ textAlign: 'right', color: 'var(--text-secondary)', paddingRight: 12 }}>
                  {c.turnover?.toFixed(2)}%
                </td>
                <td style={{ textAlign: 'right', color: 'var(--text-secondary)', paddingRight: 12 }}>
                  {c.volume_ratio?.toFixed(2)}
                </td>
                <td style={{ textAlign: 'right', color: 'var(--text-secondary)', paddingRight: 12 }}>
                  {c.float_mv ? `${c.float_mv.toFixed(0)}亿` : '-'}
                </td>
                <td style={{ textAlign: 'right', paddingRight: 12 }}>
                  <div className="score-bar-wrap">
                    <div className="score-bar-track">
                      <div
                        className="score-bar-fill"
                        style={{
                          width: `${c.score}%`,
                          background: c.score >= 75 ? 'var(--up)' : c.score >= 60 ? 'var(--score-mid)' : c.score >= 45 ? 'var(--accent)' : 'var(--text-tertiary)',
                        }}
                      />
                    </div>
                    <span className="score-bar-val">{c.score?.toFixed(1)}</span>
                  </div>
                </td>
                <td>
                  <span className={`signal-tag ${signalClass(c.signal)}`}>
                    {signalLabel(c.signal)}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
