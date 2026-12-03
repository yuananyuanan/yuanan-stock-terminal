import { useState } from 'react'

// 代码 → 交易所识别（与 App.tsx / CandidateTable 保持一致）
function getExchange(code: string) {
  const raw = (code || '').replace(/^(sh|sz)/, '')
  if (raw.startsWith('60')) return { cls: 'ex-sh', label: '沪' }
  if (raw.startsWith('688')) return { cls: 'ex-kc', label: '科创' }
  if (raw.startsWith('00')) return { cls: 'ex-sz', label: '深' }
  if (raw.startsWith('300') || raw.startsWith('301')) return { cls: 'ex-cy', label: '创业' }
  if (raw.startsWith('8') || raw.startsWith('4')) return { cls: 'ex-bj', label: '北交' }
  return { cls: 'ex-sz', label: '深' }
}

export default function SearchBar({ onSelect }: { onSelect: (code: string) => void }) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<any[]>([])
  const [open, setOpen] = useState(false)

  const search = async (q: string) => {
    setQuery(q)
    if (q.length < 1) { setResults([]); setOpen(false); return }
    try {
      const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`)
      const data = await res.json()
      setResults(data.slice(0, 20))
      setOpen(true)
    } catch { setResults([]) }
  }

  return (
    <div className="sidebar-search">
      <div className="search-wrap">
          <input
              className="search-input"
              type="text"
              value={query}
              onChange={e => search(e.target.value)}
              onFocus={() => results.length > 0 && setOpen(true)}
              onBlur={() => setTimeout(() => setOpen(false), 200)}
              placeholder="搜索代码/名称/拼音..."
            />
        {open && results.length > 0 && (
          <div className="search-dropdown">
            {results.map(r => {
              const cleanCode = (r.code || '').replace(/^(sh|sz)/, '')
              const ex = r.market ? { cls: '', label: r.market } : getExchange(r.code)
              // 用 .ex-badge CSS 类而非硬编码颜色
              const exCls = r.market
                ? ({ '沪': 'ex-sh', '深': 'ex-sz', '科创': 'ex-kc', '创业': 'ex-cy', '北交': 'ex-bj' } as Record<string, string>)[r.market] || 'ex-sz'
                : ex.cls
              return (
              <div
                key={r.code}
                className="search-item"
                onClick={() => { onSelect(r.code); setQuery(''); setOpen(false) }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 4, minWidth: 0 }}>
                  <span className="search-result-name" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{r.name || cleanCode}</span>
                  <span className={`ex-badge ${exCls}`} style={{ flexShrink: 0 }}>{ex.label}</span>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexShrink: 0 }}>
                  <span className="search-result-code">{cleanCode}</span>
                  {r.price > 0 && <span style={{ fontSize: 12, fontWeight: 600, color: (r.pct || 0) >= 0 ? 'var(--up)' : 'var(--down)', whiteSpace: 'nowrap' }}>{(r.pct || 0) >= 0 ? '+' : ''}{(r.pct || 0).toFixed(2)}%</span>}
                </div>
              </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
