import { useEffect, useRef, useState, useMemo } from 'react'
import type { StockDetail } from '../types'

interface Props {
  detail: StockDetail | null
  code: string | null
  show: boolean
  onClose: () => void
  onAddWatch: (code: string) => void
  onRefresh?: () => void
}

function getExchange(code: string) {
  const raw = (code || '').replace(/^(sh|sz)/, '')
  if (raw.startsWith('60')) return { cls: 'ex-sh', label: '沪' }
  if (raw.startsWith('688')) return { cls: 'ex-kc', label: '科创' }
  if (raw.startsWith('00')) return { cls: 'ex-sz', label: '深' }
  if (raw.startsWith('300') || raw.startsWith('301')) return { cls: 'ex-cy', label: '创业' }
  if (raw.startsWith('8') || raw.startsWith('4')) return { cls: 'ex-bj', label: '北交' }
  return { cls: 'ex-sz', label: '深' }
}
function stripCode(code: string) { return (code || '').replace(/^(sh|sz)/, '') }

export default function StockDetailPanel({ detail, code, show, onClose, onAddWatch, onRefresh }: Props) {
  if (!show) return null

  const scode = stripCode(code || '')
  const ex = getExchange(code || '')
  const loading = !detail

  return (
    <>
      <div className="detail-overlay show" onClick={onClose} />
      <div className="detail-modal">
        <div className="detail-modal-header">
          <button onClick={() => onAddWatch(code || '')} style={{
            display: 'inline-flex', alignItems: 'center', gap: 3,
            padding: '4px 9px', borderRadius: 5, border: '1px solid var(--accent, #fbbf24)',
            background: 'var(--accent-dim, rgba(251,191,36,0.1))', color: 'var(--accent, #fbbf24)',
            fontSize: 11, fontWeight: 600, cursor: 'pointer',
          }}>
            <span style={{ fontSize: 13, lineHeight: 1 }}>+</span>自选
          </button>
          <button className="detail-modal-btn" onClick={onClose}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </div>

        <div className="detail-modal-body">
          {loading ? (
            <SkeletonLoader />
          ) : (
            <DetailContent detail={detail} code={code} scode={scode} ex={ex} onRefresh={onRefresh} />
          )}
        </div>
      </div>
    </>
  )
}

function SkeletonLoader() {
  return (
    <div className="skeleton-wrap">
      <div className="skeleton-head">
        <div><div className="sk-line sk-name" /><div className="sk-line sk-code" /></div>
        <div className="sk-price" />
      </div>
      <div className="sk-grid"><div className="sk-box" /><div className="sk-box" /><div className="sk-box" /><div className="sk-box" /></div>
      <div className="sk-chart" />
      <div className="sk-grid"><div className="sk-box" /><div className="sk-box" /></div>
    </div>
  )
}

function DetailContent({ detail, code, scode, ex, onRefresh }: any) {
  const chartRef = useRef<HTMLDivElement>(null)
  const hasIntraday = (detail?.intraday || []).length > 0
  const [chartMode, setChartMode] = useState<'daily' | 'intraday'>(hasIntraday ? 'intraday' : 'daily')
  const ecInstance = useRef<any>(null)
  const renderKey = useRef(0)

  const indicators = detail?.indicators
  const rsiVal = indicators?.rsi?.rsi?.slice(-1)[0]
  const wrVal = indicators?.wr?.wr?.slice(-1)[0]
  const macdVal = indicators?.macd
  const kdjVal = indicators?.kdj

  const priceLimitPct = useMemo(() => {
    const raw = (code || '').replace(/^(sh|sz)/, '')
    return raw.startsWith('688') || raw.startsWith('300') ? 20 : 10
  }, [code])

    const intradayNote = useMemo(() => {
    if (!hasIntraday || !detail?.intraday?.length) return ''
    const now = new Date()
    const day = now.getDay()
    const t = now.getHours() * 60 + now.getMinutes()
    const isLunch = day >= 1 && day <= 5 && t > 11 * 60 + 30 && t < 13 * 60
    if (isLunch) return '午间休市，显示今日上午分时（不刷新）'
    const isLive = day >= 1 && day <= 5 && ((9 * 60 + 30 <= t && t <= 11 * 60 + 30) || (13 * 60 <= t && t <= 15 * 60))
    if (isLive) return '盘中实时（数据逐步更新）'
    const firstBar = detail.intraday[0]
    const dateStr = firstBar?.t ? String(firstBar.t).slice(0, 8) : ''
    if (dateStr && dateStr.length === 8) {
      return `非交易时段，显示最近交易日：${dateStr.slice(0,4)}-${dateStr.slice(4,6)}-${dateStr.slice(6,8)}`
    }
    return '非交易时段，显示最近交易日数据'
  }, [hasIntraday, detail?.intraday])

  // 渲染图表 — 构建 option（daily / intraday 两种模式），供初始化与数据更新共用
  const applyChartOption = (chart: any, refresh = false) => {
    if (chartMode === 'daily' && detail?.kline?.length) {
      const dates = detail.kline.map((k: any) => k.date)
      const ohlc = detail.kline.map((k: any) => [k.open, k.close, k.low, k.high])
      const vols = detail.kline.map((k: any) => k.volume)
      const closes = detail.kline.map((k: any) => k.close)
      const ma = (n: number) => closes.map((_: number, i: number) => i < n - 1 ? null : closes.slice(i - n + 1, i + 1).reduce((a: number, b: number) => a + b, 0) / n)

      chart.setOption({
        backgroundColor: 'transparent',
        grid: [
          { left: '8%', right: '3%', top: 5, height: '62%' },
          { left: '8%', right: '3%', top: '74%', height: '18%' },
        ],
        xAxis: [
          { type: 'category', data: dates, gridIndex: 0, axisLabel: { show: false }, axisLine: { lineStyle: { color: 'rgba(255,255,255,0.1)' } } },
          { type: 'category', data: dates, gridIndex: 1, axisLabel: { color: 'rgba(255,255,255,0.3)', fontSize: 9 }, axisLine: { lineStyle: { color: 'rgba(255,255,255,0.1)' } } },
        ],
        yAxis: [
          { type: 'value', gridIndex: 0, scale: true, axisLabel: { color: 'rgba(255,255,255,0.3)', fontSize: 9 }, splitLine: { lineStyle: { color: 'rgba(255,255,255,0.05)' } } },
          { type: 'value', gridIndex: 1, axisLabel: { show: false }, splitLine: { show: false } },
        ],
        series: [
          { type: 'candlestick', data: ohlc, itemStyle: { color: '#f43f5e', color0: '#22c55e', borderColor: '#f43f5e', borderColor0: '#22c55e' }, xAxisIndex: 0, yAxisIndex: 0 },
          { type: 'line', data: ma(5), smooth: true, symbol: 'none', lineStyle: { color: '#fbbf24', width: 1, type: 'dashed' }, name: 'MA5' },
          { type: 'line', data: ma(10), smooth: true, symbol: 'none', lineStyle: { color: '#6366f1', width: 1, type: 'dashed' }, name: 'MA10' },
          { type: 'line', data: ma(20), smooth: true, symbol: 'none', lineStyle: { color: '#ec4899', width: 1, type: 'dashed' }, name: 'MA20' },
          { type: 'bar', data: vols, xAxisIndex: 1, yAxisIndex: 1, itemStyle: { color: (p: any) => ohlc[p.dataIndex]?.[1] >= ohlc[p.dataIndex]?.[0] ? 'rgba(244,63,94,0.3)' : 'rgba(34,197,94,0.3)' } },
        ],
      }, { notMerge: true })
    } else if (chartMode === 'intraday' && hasIntraday) {
      const bars: any[] = detail.intraday || []

      // 全天时间轴：9:30-11:30 + 13:00-15:00（共242槽），午休留空、逐步填充
      const buildFullTimeline = (): string[] => {
        const slots: string[] = []
        const push = (h: number, m: number) => slots.push(String(h).padStart(2, '0') + String(m).padStart(2, '0'))
        for (let h = 9; h <= 11; h++) {
          const mStart = h === 9 ? 30 : 0
          const mMax = h === 11 ? 30 : 59
          for (let m = mStart; m <= mMax; m++) push(h, m)
        }
        for (let h = 13; h <= 15; h++) {
          const mMax = h === 15 ? 0 : 59
          for (let m = 0; m <= mMax; m++) push(h, m)
        }
        return slots
      }
      const FULL = buildFullTimeline()
      const idxOf = (t: any): number => {
        const s = String(t || '')
        // 兼容多种时间格式：20260811093100(14位)→取位置8-12得0931、202608070930(12位)→取最后4位得0930
        const hhmm = s.length >= 12 ? s.slice(8, 12) : (s.length >= 4 ? s.slice(-4) : '')
        return hhmm ? FULL.indexOf(hhmm) : -1
      }

      // 映射到全天轴；用真实成交额算 VWAP = 累计成交额 / (累计量×100)
      const N = FULL.length
      const priceArr: any[] = new Array(N).fill(null)
      const avgArr: any[] = new Array(N).fill(null)
      const volArr: any[] = new Array(N).fill(null)
      const amtArr: any[] = new Array(N).fill(null) // 累计成交额（元）
      let cumV = 0, cumA = 0
      bars.forEach((d: any) => {
        const idx = idxOf(d.t)
        if (idx < 0) return
        const v = d.v || 0      // 手
        const amt = d.amt || 0 // 元（每分钟）
        cumV += v
        cumA += amt
        const vwap = cumV > 0 ? cumA / (cumV * 100) : (d.c || 0)
        priceArr[idx] = d.c
        avgArr[idx] = vwap
        volArr[idx] = v
        amtArr[idx] = cumA
      })

      const validPrices = priceArr.filter((p: any) => p != null) as number[]
      const lastClose = detail.prev_close || (validPrices[0] ?? 0) || 0
      const hasBase = lastClose > 0
      const lastValid = [...priceArr].reverse().find((p: any) => p != null)
      const up = hasBase && (lastValid ?? 0) >= lastClose
      const lineColor = up ? '#f43f5e' : '#22c55e' // 涨红跌绿（A股习惯）

      // 标准时点标签 + 午休竖虚线（仅在 11:30 处，不显示 13:00 标签）
      const KEY_TIMES = new Set(['0930', '1000', '1030', '1100', '1130', '1330', '1400', '1430', '1500'])
      const labels = FULL.map((s: string) => (KEY_TIMES.has(s) ? `${s.slice(0, 2)}:${s.slice(2, 4)}` : ''))
      const noonIdx = FULL.indexOf('1130')

      const pad = hasBase ? lastClose * (priceLimitPct / 100) : 0
      const ymin = hasBase ? lastClose - pad : (validPrices.length ? Math.min(...validPrices) : 0)
      const ymax = hasBase ? lastClose + pad : (validPrices.length ? Math.max(...validPrices) : 1)

      // 全天成交额合计（用于副标题）
      const totalAmt = cumA
      const fmtAmt = (a: number) => (a >= 1e8 ? (a / 1e8).toFixed(2) + '亿' : (a / 1e4).toFixed(1) + '万')

      const tooltipCfg = {
        trigger: 'axis',
        axisPointer: { type: 'line', lineStyle: { color: 'rgba(255,255,255,0.2)' } },
        backgroundColor: 'rgba(20,20,30,0.9)',
        borderColor: 'rgba(255,255,255,0.1)',
        textStyle: { color: '#e5e7eb', fontSize: 11 },
        formatter: (params: any) => {
          const i = params[0].dataIndex
          const t = FULL[i]
          const pr = priceArr[i]
          const av = avgArr[i]
          const vv = volArr[i]
          const aa = amtArr[i]
          if (pr == null) return ''
          const pct = hasBase ? ((pr - lastClose) / lastClose) * 100 : 0
          return [
            `${t.slice(0, 2)}:${t.slice(2)}`,
            `价 ${pr.toFixed(2)}　${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`,
            `均 ${av != null ? av.toFixed(2) : '-'}`,
            `量 ${vv != null ? (vv / 10000).toFixed(2) + '万手' : '-'}`,
            `额 ${aa != null ? fmtAmt(aa) : '-'}`,
          ].join('<br/>')
        },
      }

      // 实时刷新：仅更新动态数据（价格/均价/量/标题/坐标轴），保留 markLine
      // （昨收 + 午休两根参考虚线）不重绘，避免刷新时虚线闪烁
      if (refresh) {
        chart.setOption({
          title: { text: `成交额 ${fmtAmt(totalAmt)}`, right: 10, top: 2, textStyle: { color: 'rgba(255,255,255,0.45)', fontSize: 10 } },
          tooltip: tooltipCfg,
          yAxis: [{ gridIndex: 0, min: ymin, max: ymax }],
          series: [
            {
              type: 'line', data: priceArr, lineStyle: { color: lineColor, width: 1.5 },
              areaStyle: {
                color: {
                  type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
                  colorStops: [
                    { offset: 0, color: up ? 'rgba(244,63,94,0.22)' : 'rgba(34,197,94,0.22)' },
                    { offset: 1, color: 'rgba(0,0,0,0)' },
                  ],
                },
              },
            },
            { type: 'line', data: avgArr, lineStyle: { color: '#f5b301', width: 1.2 } },
            {
              type: 'bar', data: volArr,
              itemStyle: {
                color: (p: any) => {
                  const pr = priceArr[p.dataIndex]
                  if (pr == null) return 'transparent'
                  return pr >= lastClose ? 'rgba(244,63,94,0.35)' : 'rgba(34,197,94,0.35)'
                },
              },
            },
          ],
        }, { notMerge: false })
        return
      }

      chart.setOption({
        backgroundColor: 'transparent',
        title: {
          text: `成交额 ${fmtAmt(totalAmt)}`,
          right: 10, top: 2,
          textStyle: { color: 'rgba(255,255,255,0.45)', fontSize: 10 },
        },
        tooltip: tooltipCfg,
        grid: [
          { left: '8%', right: '8%', top: 22, height: '58%' },
          { left: '8%', right: '8%', top: '76%', height: '16%' },
        ],
        xAxis: [
          {
            type: 'category', gridIndex: 0, data: labels, boundaryGap: false,
            axisLabel: { color: 'rgba(255,255,255,0.45)', fontSize: 9, interval: 0 },
            axisLine: { lineStyle: { color: 'rgba(255,255,255,0.1)' } },
            axisTick: { show: false },
          },
          {
            type: 'category', gridIndex: 1, data: labels, boundaryGap: false,
            axisLabel: { show: false },
            axisLine: { lineStyle: { color: 'rgba(255,255,255,0.1)' } },
            axisTick: { show: false },
          },
        ],
        yAxis: [
          {
            type: 'value', gridIndex: 0, scale: true, min: ymin, max: ymax, position: 'left',
            axisLabel: { color: 'rgba(255,255,255,0.3)', fontSize: 9, formatter: (v: number) => v.toFixed(2) },
            splitLine: { lineStyle: { color: 'rgba(255,255,255,0.05)' } },
          },
          {
            type: 'value', gridIndex: 0, scale: true,
            min: hasBase ? -priceLimitPct : undefined, max: hasBase ? priceLimitPct : undefined,
            position: 'right',
            axisLabel: { color: 'rgba(255,255,255,0.3)', fontSize: 9, formatter: (v: number) => v.toFixed(0) + '%' },
            splitLine: { show: false },
          },
          {
            type: 'value', gridIndex: 1, scale: true,
            axisLabel: { show: false },
            splitLine: { show: false },
          },
        ],
        series: [
          {
            type: 'line', data: priceArr, xAxisIndex: 0, yAxisIndex: 0,
            smooth: true, showSymbol: false, connectNulls: false,
            lineStyle: { color: lineColor, width: 1.5 },
            areaStyle: {
              color: {
                type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
                colorStops: [
                  { offset: 0, color: up ? 'rgba(244,63,94,0.22)' : 'rgba(34,197,94,0.22)' },
                  { offset: 1, color: 'rgba(0,0,0,0)' },
                ],
              },
            },
            markLine: {
              silent: true, symbol: 'none', label: { show: false },
              data: [
                { yAxis: lastClose, lineStyle: { color: 'rgba(255,255,255,0.25)', type: 'dashed' } },
                { xAxis: noonIdx, lineStyle: { color: 'rgba(255,255,255,0.35)', type: 'dashed' } },
              ],
            },
          },
          {
            type: 'line', data: avgArr, xAxisIndex: 0, yAxisIndex: 0,
            smooth: true, showSymbol: false, connectNulls: false,
            lineStyle: { color: '#f5b301', width: 1.2 },
          },
          {
            type: 'bar', data: volArr, xAxisIndex: 1, yAxisIndex: 2,
            itemStyle: {
              color: (p: any) => {
                const pr = priceArr[p.dataIndex]
                if (pr == null) return 'transparent'
                return pr >= lastClose ? 'rgba(244,63,94,0.35)' : 'rgba(34,197,94,0.35)'
              },
            },
          },
        ],
      }, { notMerge: true })
    } else if (chartMode === 'intraday') {
      chart.setOption({
        title: { text: '暂无分时数据', left: 'center', top: 'center', textStyle: { color: 'rgba(255,255,255,0.3)', fontSize: 12 } },
        backgroundColor: 'transparent',
      }, { notMerge: true })
    }
  }

  // 初始化 / 重建 ECharts 实例（仅 chartMode 或容器尺寸变化时）
  useEffect(() => {
    const container = chartRef.current
    if (!container) return
    const ec = (window as any).echarts
    if (!ec) {
      const t = setTimeout(() => renderKey.current++, 200)
      return () => clearTimeout(t)
    }
    if (ecInstance.current) { ecInstance.current.dispose(); ecInstance.current = null }
    const raf = requestAnimationFrame(() => {
      if (!chartRef.current) return
      ecInstance.current = ec.init(chartRef.current)
      applyChartOption(ecInstance.current)
    })
    const h = () => { try { ecInstance.current?.resize() } catch {} }
    window.addEventListener('resize', h)
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', h) }
  }, [chartMode, code, renderKey.current])

  // 数据变化 → 仅更新动态数据（刷新模式，保留参考虚线不重绘，避免闪烁）
  useEffect(() => {
    if (ecInstance.current) applyChartOption(ecInstance.current, true)
  }, [detail, hasIntraday, priceLimitPct, chartMode])

  // 分时实时刷新：仅交易时段（intraday_realtime 为真）每 15s 重新拉取
  useEffect(() => {
    if (chartMode !== 'intraday' || !detail?.intraday_realtime || !onRefresh) return
    const id = setInterval(() => { onRefresh() }, 15000)
    return () => clearInterval(id)
  }, [chartMode, detail?.intraday_realtime, onRefresh])

  return (
    <>
      {intradayNote && (
        <div className="detail-status-banner">
          <span className="detail-status-dot" style={{ background: 'var(--text-tertiary)' }} />
          {intradayNote}
        </div>
      )}

      <div className="detail-card">
        <div className="detail-head">
          <div className="detail-head-top">
            <div className="detail-head-left">
              <div className="detail-name">{detail.name} <span className={`ex-badge ${ex.cls}`}>{ex.label}</span></div>
              <div className="detail-code">{scode}</div>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, marginTop: 6 }}>
                <span className="detail-price">{detail.price?.toFixed(2)}</span>
                <span className={`detail-pct ${(detail.pct || 0) >= 0 ? 'up' : 'down'}`}>
                  {(detail.pct || 0) >= 0 ? '+' : ''}{detail.pct?.toFixed(2)}%
                </span>
              </div>
            </div>
            <div className="detail-head-right">
              <div className="detail-stat-cell"><span className="detail-stat-label">开盘</span><span className="detail-stat-val">{detail.open?.toFixed(2)}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">昨收</span><span className="detail-stat-val">{detail.prev_close?.toFixed(2)}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">最高</span><span className="detail-stat-val">{detail.high?.toFixed(2)}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">最低</span><span className="detail-stat-val">{detail.low?.toFixed(2)}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">振幅</span><span className="detail-stat-val">{(detail.amplitude || 0).toFixed(2)}%</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">换手</span><span className="detail-stat-val">{(detail.turnover || 0).toFixed(2)}%</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">量比</span><span className="detail-stat-val">{(detail.volume_ratio || 0).toFixed(2)}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">成交</span><span className="detail-stat-val">{((detail.amount || 0) / 10000) > 0.01 ? ((detail.amount || 0) / 10000).toFixed(2) + '亿' : ((detail.amount || 0) > 0 ? (detail.amount || 0).toFixed(0) + '万' : '-')}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">市值</span><span className="detail-stat-val">{(detail.total_mv || detail.float_mv || 0) > 0 ? (detail.total_mv || detail.float_mv || 0).toFixed(0) + '亿' : '-'}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">地域</span><span className="detail-stat-val">{detail.sector || '-'}</span></div>
              <div className="detail-stat-cell"><span className="detail-stat-label">行业</span><span className="detail-stat-val">{detail.industry || '-'}</span></div>
            </div>
          </div>
        </div>
      </div>

      <div className="detail-chips">
        {rsiVal != null && <span className="detail-chip" style={{ color: rsiVal > 70 ? 'var(--up)' : rsiVal < 30 ? 'var(--down)' : 'var(--text-secondary)' }}>RSI {rsiVal?.toFixed(0)}</span>}
        {wrVal != null && <span className="detail-chip" style={{ color: wrVal > -20 ? 'var(--up)' : wrVal < -80 ? 'var(--down)' : 'var(--text-secondary)' }}>WR {wrVal?.toFixed(0)}</span>}
        {macdVal && <span className="detail-chip" style={{ color: (macdVal.dif.slice(-1)[0] || 0) > (macdVal.dea.slice(-1)[0] || 0) ? 'var(--up)' : 'var(--down)' }}>MACD {(macdVal.dif.slice(-1)[0] || 0) > (macdVal.dea.slice(-1)[0] || 0) ? '金叉' : '死叉'}</span>}
        {kdjVal && <span className="detail-chip">K {(kdjVal.k.slice(-1)[0] || 0).toFixed(1)} D {(kdjVal.d.slice(-1)[0] || 0).toFixed(1)}</span>}
        {detail.strategy_scores && <span className="detail-chip" style={{ color: 'var(--accent)' }}>{Object.keys(detail.strategy_scores).length} 策略</span>}
      </div>

      {/* 图表卡片：分时在左，日线在右 */}
      <div className="detail-card">
        <div className="detail-section-title" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', gap: 4 }}>
            <button
              onClick={() => setChartMode('intraday')}
              style={{
                padding: '4px 14px', borderRadius: 6, border: 'none',
                background: chartMode === 'intraday' ? 'var(--accent, #fbbf24)' : 'var(--cell-bg, rgba(255,255,255,0.04))',
                color: chartMode === 'intraday' ? '#000' : 'var(--text-secondary, #aaa)',
                fontSize: 12, fontWeight: 600, cursor: 'pointer', transition: 'all 0.2s',
              }}
            >分时</button>
            <button
              onClick={() => setChartMode('daily')}
              style={{
                padding: '4px 14px', borderRadius: 6, border: 'none',
                background: chartMode === 'daily' ? 'var(--accent, #fbbf24)' : 'var(--cell-bg, rgba(255,255,255,0.04))',
                color: chartMode === 'daily' ? '#000' : 'var(--text-secondary, #aaa)',
                fontSize: 12, fontWeight: 600, cursor: 'pointer', transition: 'all 0.2s',
              }}
            >日线</button>
          </div>
          {chartMode === 'intraday' && <span style={{ fontSize: 10, color: 'var(--text-tertiary)' }}>涨跌幅 ±{priceLimitPct}%</span>}
        </div>
        <div ref={chartRef} style={{ width: '100%', height: 320 }} />
      </div>

      {detail.strategy_scores && Object.keys(detail.strategy_scores).length > 0 && (
        <div className="detail-card">
          <div className="detail-section-title">策略评分</div>
          {Object.entries(detail.strategy_scores).map(([name, s]) => (
            <div key={name} className="detail-strategy-row">
              <span className="detail-strategy-name">{name}</span>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <div className="detail-score-bar">
                  <div className="detail-score-fill" style={{ width: `${Math.min(100, (s as any).score)}%`, background: (s as any).score >= 60 ? 'var(--up)' : (s as any).score >= 40 ? 'var(--accent)' : 'var(--text-tertiary)' }} />
                </div>
                <span className="detail-strategy-score" style={{ color: (s as any).score >= 60 ? 'var(--up)' : (s as any).score >= 40 ? 'var(--accent)' : 'var(--text-secondary)' }}>
                  {(s as any).score.toFixed(1)}
                </span>
                <span className={`signal-tag ${(s as any).signal === 'strong_buy' ? 'signal-strong' : (s as any).signal === 'buy' ? 'signal-buy' : (s as any).signal === 'watch' ? 'signal-watch' : 'signal-weak'}`}>
                  {(s as any).signal === 'strong_buy' ? '强烈买入' : (s as any).signal === 'buy' ? '买入' : (s as any).signal === 'watch' ? '关注' : '弱'}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  )
}
