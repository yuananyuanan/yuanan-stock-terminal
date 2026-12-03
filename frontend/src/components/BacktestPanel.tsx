import { useState, useEffect, useRef } from 'react'
import type { BacktestStats } from '../types'

interface Props {
  stats: BacktestStats | null
  onRun: (params: Record<string, unknown>) => Promise<void>
  strategies?: { name: string; description: string; category: string }[]
}

export default function BacktestPanel({ stats, onRun, strategies }: Props) {
  const [startDate, setStartDate] = useState(() => { const d = new Date(); d.setDate(d.getDate() - 90); return d.toISOString().split('T')[0] })
  const [endDate, setEndDate] = useState(() => new Date().toISOString().split('T')[0])
  const [topN, setTopN] = useState(10)
  const [capital, setCapital] = useState(100000)
  const [strategy, setStrategy] = useState('all')
  const [loading, setLoading] = useState(false)
  const [tradeFilter, setTradeFilter] = useState<'all' | 'win' | 'loss'>('all')
  const chartRef = useRef<HTMLDivElement>(null)
  const chartInst = useRef<any>(null)

  const run = async () => {
    setLoading(true)
    await onRun({ start_date: startDate, end_date: endDate, top_n: topN, initial_capital: capital, strategy })
    setLoading(false)
  }

  // 绘制净值曲线
  useEffect(() => {
    if (!chartRef.current || !stats?.equity_curve?.length) return
    const ec = (window as any).echarts
    if (!ec) return

    if (!chartInst.current) chartInst.current = ec.init(chartRef.current)
    const chart = chartInst.current
    const dates = stats.equity_curve.map((p: any) => p.date)
    const equity = stats.equity_curve.map((p: any) => p.equity)
    const initCapital = equity[0] || capital
    const returns = equity.map((v: number) => ((v / initCapital - 1) * 100).toFixed(2))

    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      grid: { left: 60, right: 20, top: 10, bottom: 24 },
      xAxis: { type: 'category', data: dates, axisLabel: { color: 'rgba(255,255,255,0.3)', fontSize: 9 } },
      yAxis: { type: 'value', axisLabel: { color: 'rgba(255,255,255,0.3)', fontSize: 9, formatter: (v: number) => (v / 10000).toFixed(0) + '万' }, splitLine: { lineStyle: { color: 'rgba(255,255,255,0.05)' } } },
      series: [{
        type: 'line', data: equity, smooth: true, symbol: 'none',
        lineStyle: { color: '#fbbf24', width: 2 },
        areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: 'rgba(251,191,36,0.15)' }, { offset: 1, color: 'rgba(251,191,36,0.02)' }] } },
      }],
    })
  }, [stats, capital])

  const filteredTrades = stats?.trades?.filter(t => {
    if (tradeFilter === 'win') return t.is_win
    if (tradeFilter === 'loss') return !t.is_win
    return true
  }) || []

  return (
    <div>
      {/* 参数面板 */}
      <div className="table-wrapper" style={{ padding: 20, marginBottom: 16 }}>
        <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--accent)', marginBottom: 16 }}>回测参数</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12, marginBottom: 16 }}>
          <div className="form-group">
            <label className="form-label">开始日期</label>
            <input className="form-input" type="date" value={startDate} onChange={e => setStartDate(e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label">结束日期</label>
            <input className="form-input" type="date" value={endDate} onChange={e => setEndDate(e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label">选择策略</label>
            <select className="form-input" value={strategy} onChange={e => setStrategy(e.target.value)} style={{ cursor: 'pointer' }}>
              <option value="all">全部策略</option>
              {strategies?.map(s => (
                <option key={s.name} value={s.name}>{s.name}</option>
              ))}
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">每日选股数</label>
            <input className="form-input" type="number" value={topN} onChange={e => setTopN(+e.target.value)} min={1} max={50} />
          </div>
          <div className="form-group">
            <label className="form-label">初始资金</label>
            <input className="form-input" type="number" value={capital} onChange={e => setCapital(+e.target.value)} min={10000} step={10000} />
          </div>
        </div>
        <button className="btn-primary" onClick={run} disabled={loading}>
          {loading ? '回测中...' : '执行回测'}
        </button>
      </div>

      {stats && stats.total_trades > 0 ? (
        <>
          {/* 关键指标卡片 */}
          <div className="stat-grid">
            <MetricCard label="年化收益" value={`${stats.annual_return >= 0 ? '+' : ''}${stats.annual_return}%`} color={stats.annual_return >= 0 ? '#f43f5e' : '#22c55e'} />
            <MetricCard label="累计收益" value={`${stats.total_return >= 0 ? '+' : ''}${stats.total_return}%`} color={stats.total_return >= 0 ? '#f43f5e' : '#22c55e'} />
            <MetricCard label="最大回撤" value={`${stats.max_drawdown}%`} color="#22c55e" />
            <MetricCard label="夏普比率" value={String(stats.sharpe_ratio)} color={stats.sharpe_ratio >= 1 ? '#f43f5e' : stats.sharpe_ratio >= 0.5 ? '#fbbf24' : '#6b7280'} />
          </div>
          <div className="stat-grid" style={{ marginBottom: 16 }}>
            <MetricCard label="总交易" value={String(stats.total_trades)} color="var(--text-primary)" />
            <MetricCard label="胜率" value={`${stats.win_rate}%`} color={stats.win_rate >= 50 ? '#f43f5e' : '#22c55e'} />
            <MetricCard label="盈亏比" value={String(stats.profit_factor)} color={stats.profit_factor >= 1.5 ? '#f43f5e' : stats.profit_factor >= 1 ? '#fbbf24' : '#6b7280'} />
            <MetricCard label="平均收益" value={`${stats.avg_return >= 0 ? '+' : ''}${stats.avg_return}%`} color={stats.avg_return >= 0 ? '#f43f5e' : '#22c55e'} />
          </div>

          {/* 净值曲线 */}
          {stats.equity_curve?.length > 0 && (
            <div className="table-wrapper" style={{ padding: 16, marginBottom: 16 }}>
              <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)', marginBottom: 8 }}>净值曲线</div>
              <div ref={chartRef} style={{ width: '100%', height: 260 }} />
            </div>
          )}

          {/* 交易明细 */}
          {stats.trades?.length > 0 && (
            <div className="table-wrapper">
              <div className="table-toolbar">
                <span>交易明细</span>
                <div style={{ display: 'flex', gap: 6 }}>
                  {(['all', 'win', 'loss'] as const).map(f => (
                    <button key={f} onClick={() => setTradeFilter(f)} style={{
                      padding: '2px 8px', borderRadius: 10, border: 'none', fontSize: 10,
                      background: tradeFilter === f ? 'var(--accent)' : 'var(--cell-bg)',
                      color: tradeFilter === f ? '#000' : 'var(--text-secondary)',
                      cursor: 'pointer',
                    }}>
                      {f === 'all' ? '全部' : f === 'win' ? '盈利' : '亏损'}
                    </button>
                  ))}
                  <span style={{ fontSize: 11 }}>{filteredTrades.length} 笔</span>
                </div>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table className="stock-table">
                  <thead>
                    <tr>
                      <th>日期</th><th>代码</th><th>名称</th><th>买入价</th><th>卖出价</th><th>收益</th><th>策略</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredTrades.slice(-50).map((t, i) => (
                      <tr key={i}>
                        <td style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{t.date}</td>
                        <td style={{ fontSize: 11, fontFamily: 'monospace' }}>{t.code}</td>
                        <td style={{ fontSize: 12, fontWeight: 500 }}>{t.name}</td>
                        <td style={{ textAlign: 'right', fontFamily: 'monospace' }}>{t.buy_price?.toFixed(2)}</td>
                        <td style={{ textAlign: 'right', fontFamily: 'monospace' }}>{t.sell_price?.toFixed(2)}</td>
                        <td style={{ textAlign: 'right', fontWeight: 600 }}>
                          <span className={t.return_pct >= 0 ? 'up' : 'down'}>
                            {t.return_pct >= 0 ? '+' : ''}{t.return_pct?.toFixed(2)}%
                          </span>
                        </td>
                        <td style={{ fontSize: 10, color: 'var(--text-tertiary)' }}>{t.strategy}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      ) : (
        <div className="table-wrapper">
          <div className="empty-state">暂无回测数据</div>
          <div className="empty-state" style={{ fontSize: 11, color: 'var(--text-disabled)', marginTop: 0 }}>配置参数后点击「执行回测」即可运行历史回测</div>
        </div>
      )}
    </div>
  )
}

function MetricCard({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div className="stat-card">
      <div className="stat-label">{label}</div>
      <div className="stat-value" style={{ color, fontSize: 20 }}>{value}</div>
    </div>
  )
}
