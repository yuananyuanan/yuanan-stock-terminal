import { useState, useEffect, useRef, useCallback } from 'react'
import type { IndexQuote, IndexDetail } from '../types'
import { api } from '../services/api'

interface Props {
  indices: Record<string, IndexQuote>
}

// 13 个指数的代码和简称映射
const ALL_INDICES: { code: string; label: string }[] = [
  { code: 'sh000001', label: '上证' },
  { code: 'sz399001', label: '深证' },
  { code: 'sz399006', label: '创业板' },
  { code: 'sh000688', label: '科创50' },
  { code: 'sh000016', label: '上证50' },
  { code: 'sh000300', label: '沪深300' },
  { code: 'sh000905', label: '中证500' },
  { code: 'sh000852', label: '中证1000' },
  { code: 'sz399005', label: '中小100' },
  { code: 'sz399106', label: '深综指' },
  { code: 'sz399303', label: '国证2000' },
  { code: 'sz399673', label: '创50' },
  { code: 'sh000689', label: '科创创50' },
]

// 格式化金额（资金流）
function fmtAmount(amount: number): string {
  const abs = Math.abs(amount)
  if (abs >= 1e8) return (amount / 1e8).toFixed(2) + '亿'
  if (abs >= 1e4) return (amount / 1e4).toFixed(0) + '万'
  return amount.toFixed(0)
}

export default function IndexCards({ indices }: Props) {
  const [detailCode, setDetailCode] = useState<string | null>(null)
  const [detail, setDetail] = useState<IndexDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  // 加载指数详情
  const loadDetail = useCallback(async (code: string) => {
    setDetailLoading(true)
    setDetailCode(code)
    try {
      const d = await api.indexDetail(code)
      setDetail(d)
    } catch {
      setDetail(null)
    } finally {
      setDetailLoading(false)
    }
  }, [])

  const closeDetail = () => {
    setDetailCode(null)
    setDetail(null)
  }

  return (
    <>
      {/* 指数卡片水平滚动区 */}
      <div style={{
        display: 'flex', gap: 8, overflowX: 'auto', paddingBottom: 8,
        scrollbarWidth: 'thin', marginBottom: 12,
      }}>
        {ALL_INDICES.map(({ code, label }) => {
          const idx = indices[code]
          if (!idx) return null
          const isUp = (idx.pct ?? 0) >= 0
          const color = isUp ? '#f43f5e' : '#22c55e'

          return (
            <div
              key={code}
              onClick={() => loadDetail(code)}
              style={{
                flex: '0 0 auto', width: 140, padding: '10px 12px',
                borderRadius: 10, cursor: 'pointer',
                background: 'var(--panel-bg, rgba(255,255,255,0.03))',
                backdropFilter: 'blur(16px)',
                border: `1px solid ${detailCode === code ? color : 'var(--border, rgba(255,255,255,0.06))'}`,
                transition: 'border-color 0.2s, box-shadow 0.2s',
                boxShadow: detailCode === code ? `0 0 0 1px ${color}30` : 'none',
              }}
            >
              {/* 名称 + 代码 */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 2 }}>
                <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-primary, #fff)' }}>
                  {idx.name || label}
                </span>
                <span style={{ fontSize: 9, color: 'var(--text-tertiary, #888)' }}>
                  {code.replace(/^[a-z]+/, '').replace(/^0+/, '')}
                </span>
              </div>

              {/* 现价 */}
              <div style={{ fontSize: 16, fontWeight: 700, fontFamily: 'monospace', color: 'var(--text-primary, #fff)', marginBottom: 1 }}>
                {idx.price?.toFixed(2) ?? '--'}
              </div>

              {/* 涨跌幅 */}
              <div style={{
                fontSize: 13, fontWeight: 600, fontFamily: 'monospace',
                color, marginBottom: 4,
              }}>
                {isUp ? '+' : ''}{idx.pct?.toFixed(2) ?? '0.00'}%
                <span style={{ fontSize: 10, marginLeft: 4, opacity: 0.7 }}>
                  {idx.change >= 0 ? '+' : ''}{idx.change?.toFixed(2) ?? '0.00'}
                </span>
              </div>

              {/* 成交额（万→亿） */}
              {idx.amount != null && idx.amount > 0 && (
                <div style={{ fontSize: 9, color: 'var(--text-tertiary, #888)', marginBottom: 4 }}>
                  成交 {(idx.amount / 10000).toFixed(0)}亿
                </div>
              )}

              {/* Mini K 线图 */}
              <MiniKlineChart code={code} color={color} />
            </div>
          )
        })}
      </div>

      {/* 指数详情弹窗 */}
      {detailCode && (
        <div
          style={{
            position: 'fixed', inset: 0, zIndex: 1000,
            background: 'rgba(0,0,0,0.5)', backdropFilter: 'blur(4px)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}
          onClick={closeDetail}
        >
          <div
            onClick={e => e.stopPropagation()}
            style={{
              width: '90%', maxWidth: 800, maxHeight: '85vh',
              background: 'var(--panel-bg, rgba(15,15,20,0.97))',
              backdropFilter: 'blur(24px)',
              border: '1px solid var(--border, rgba(255,255,255,0.06))',
              borderRadius: 16, overflow: 'hidden',
            }}
          >
            {/* 头部 */}
            <div style={{
              display: 'flex', justifyContent: 'space-between', alignItems: 'center',
              padding: '16px 20px', borderBottom: '1px solid var(--border, rgba(255,255,255,0.06))',
            }}>
              <div>
                <span style={{ fontSize: 16, fontWeight: 600, color: 'var(--text-primary, #fff)' }}>
                  {detail?.name || indices[detailCode!]?.name || '指数详情'}
                </span>
                <span style={{ fontSize: 11, color: 'var(--text-tertiary, #888)', marginLeft: 10, fontFamily: 'monospace' }}>
                  {detailCode}
                </span>
              </div>
              <button onClick={closeDetail} style={{
                background: 'none', border: 'none', color: 'var(--text-secondary, #aaa)',
                fontSize: 22, cursor: 'pointer', lineHeight: 1,
              }}>×</button>
            </div>

            {/* 内容 */}
            <div style={{ padding: '16px 20px', overflowY: 'auto', maxHeight: 'calc(85vh - 60px)' }}>
              {detailLoading ? (
                <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-tertiary, #888)' }}>
                  加载中...
                </div>
              ) : detail ? (
                <>
                  {/* 实时行情概要 */}
                  <div style={{ display: 'flex', gap: 20, marginBottom: 16 }}>
                    <QuoteCard label="现价" value={detail.price?.toFixed(2)} color="var(--text-primary)" />
                    <QuoteCard label="涨跌幅" value={`${detail.pct >= 0 ? '+' : ''}${detail.pct?.toFixed(2)}%`}
                      color={detail.pct >= 0 ? '#f43f5e' : '#22c55e'} />
                    <QuoteCard label="涨跌额" value={`${detail.change >= 0 ? '+' : ''}${detail.change?.toFixed(2)}`}
                      color={detail.change >= 0 ? '#f43f5e' : '#22c55e'} />
                  </div>

                  {/* K 线图 */}
                  {detail.kline && detail.kline.length > 0 && (
                    <div style={{ marginBottom: 16 }}>
                      <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary, #fff)', marginBottom: 8 }}>
                        K线走势（近 {detail.kline.length} 日）
                      </div>
                      <KlineChart kline={detail.kline} />
                    </div>
                  )}

                  {/* 资金流向 */}
                  <div>
                    <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary, #fff)', marginBottom: 8 }}>
                      资金流向
                    </div>
                    <FundFlowBoard flow={detail.fund_flow} />
                  </div>
                </>
              ) : (
                <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-tertiary, #888)' }}>
                  数据加载失败
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  )
}

// ---------- 子组件 ----------

function QuoteCard({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div style={{ flex: 1, textAlign: 'center' }}>
      <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)', marginBottom: 4 }}>{label}</div>
      <div style={{ fontSize: 18, fontWeight: 700, fontFamily: 'monospace', color }}>{value}</div>
    </div>
  )
}

// Mini K线（ECharts sparkline，无坐标轴）
function MiniKlineChart({ code, color }: { code: string; color: string }) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<any>(null)

  useEffect(() => {
    let cancelled = false
    api.indexDetail(code).then(detail => {
      if (cancelled || !containerRef.current || !detail.kline?.length) return
      const ec = (window as any).echarts
      if (!ec) return

      if (!chartRef.current) {
        chartRef.current = ec.init(containerRef.current)
      }
      const closes = detail.kline.map((k: any) => k.close)

      chartRef.current.setOption({
        grid: { top: 0, right: 0, bottom: 0, left: 0 },
        xAxis: { show: false, data: closes.map((_: any, i: number) => i) },
        yAxis: { show: false, min: Math.min(...closes) * 0.995, max: Math.max(...closes) * 1.005 },
        series: [{
          type: 'line',
          data: closes,
          smooth: true,
          symbol: 'none',
          lineStyle: { color, width: 1.5 },
          areaStyle: { color: new (ec as any).graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: color + '30' },
            { offset: 1, color: color + '05' },
          ])},
        }],
      }, true)
    }).catch(() => {})

    return () => {
      cancelled = true
      if (chartRef.current) {
        chartRef.current.dispose()
        chartRef.current = null
      }
    }
  }, [code, color])

  return (
    <div ref={containerRef} style={{ width: '100%', height: 36, marginTop: 2 }} />
  )
}

// K 线完整图
function KlineChart({ kline }: { kline: { date: string; open: number; close: number; high: number; low: number; volume: number }[] }) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<any>(null)

  useEffect(() => {
    if (!containerRef.current || !kline.length) return
    const ec = (window as any).echarts
    if (!ec) return

    if (!chartRef.current) {
      chartRef.current = ec.init(containerRef.current)
    }

    const dates = kline.map(k => k.date)
    const ohlc = kline.map(k => [k.open, k.close, k.low, k.high])
    const volumes = kline.map(k => k.volume)
    const isUp = (kline[kline.length - 1]?.close ?? 0) >= (kline[0]?.close ?? 0)
    const upColor = '#f43f5e'
    const downColor = '#22c55e'

    chartRef.current.setOption({
      tooltip: { trigger: 'axis' },
      grid: [
        { left: 60, right: 20, top: 10, height: '60%' },
        { left: 60, right: 20, top: '75%', height: '20%' },
      ],
      xAxis: [
        { type: 'category', data: dates, gridIndex: 0, axisLabel: { show: false }, axisTick: { show: false } },
        { type: 'category', data: dates, gridIndex: 1, axisLabel: { fontSize: 10, color: '#888' }, axisTick: { show: false } },
      ],
      yAxis: [
        { type: 'value', gridIndex: 0, axisLabel: { fontSize: 10, color: '#888' }, splitLine: { lineStyle: { color: 'rgba(255,255,255,0.04)' } } },
        { type: 'value', gridIndex: 1, axisLabel: { show: false }, splitLine: { show: false } },
      ],
      series: [
        {
          type: 'candlestick',
          data: ohlc,
          itemStyle: { color: upColor, color0: downColor, borderColor: upColor, borderColor0: downColor },
          xAxisIndex: 0, yAxisIndex: 0,
        },
        {
          type: 'bar',
          data: volumes,
          itemStyle: { color: isUp ? upColor + '40' : downColor + '40' },
          xAxisIndex: 1, yAxisIndex: 1,
        },
      ],
    }, true)
  }, [kline])

  return (
    <div ref={containerRef} style={{ width: '100%', height: 300 }} />
  )
}

// 资金流向展示板
function FundFlowBoard({ flow }: { flow: IndexDetail['fund_flow'] }) {
  const items = [
    { label: '主力净流入', value: flow.main_net },
    { label: '超大单净流入', value: flow.super_large_net },
    { label: '大单净流入', value: flow.large_net },
    { label: '中单净流入', value: flow.medium_net },
    { label: '小单净流入', value: flow.small_net },
  ]

  const maxAbs = Math.max(...items.map(i => Math.abs(i.value)), 1)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {items.map(item => {
        const isPositive = item.value >= 0
        const color = isPositive ? '#f43f5e' : '#22c55e'
        const pct = Math.abs(item.value) / maxAbs * 100
        return (
          <div key={item.label} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ width: 90, fontSize: 11, color: 'var(--text-secondary, #aaa)', textAlign: 'right' }}>
              {item.label}
            </span>
            <div style={{ flex: 1, height: 20, borderRadius: 4, background: 'rgba(255,255,255,0.03)', overflow: 'hidden' }}>
              <div style={{
                height: '100%', borderRadius: 4, width: `${pct}%`,
                background: color + '30', borderLeft: `2px solid ${color}`,
                display: 'flex', alignItems: 'center', paddingLeft: 6,
                marginLeft: isPositive ? 0 : 'auto',
              }} />
            </div>
            <span style={{
              width: 70, fontSize: 11, fontFamily: 'monospace', color,
              textAlign: 'left', fontWeight: 600,
            }}>
              {isPositive ? '+' : ''}{fmtAmount(item.value)}
            </span>
          </div>
        )
      })}
    </div>
  )
}
