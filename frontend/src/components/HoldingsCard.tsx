import { useState } from 'react'
import type { Holding } from '../types'
import BuySellPanel from './BuySellPanel'
import { api } from '../services/api'

interface HoldingsCardProps {
  holdings: Holding[]
  onTradeComplete: () => void
  onHistoryClick: () => void
  loading: boolean
}

function getExchange(code: string): string {
  const clean = code.replace(/^(sh|sz)/, '')
  if (clean.startsWith('6') || clean.startsWith('9')) return 'sh'
  if (clean.startsWith('8') || clean.startsWith('4')) return 'bj'
  return 'sz'
}

export default function HoldingsCard({ holdings, onTradeComplete, onHistoryClick, loading }: HoldingsCardProps) {
  const [tradeTarget, setTradeTarget] = useState<{ holding: Holding; mode: 'buy' | 'sell' } | null>(null)
  const [trading, setTrading] = useState(false)

  const handleBuy = async (price: number, shares: number) => {
    if (!tradeTarget) return
    const h = tradeTarget.holding
    setTrading(true)
    try {
      await api.buyStock(h.code, h.name, price, shares)
      setTradeTarget(null)
      onTradeComplete()
    } catch (e: any) {
      throw new Error(e.message || '买入失败')
    } finally {
      setTrading(false)
    }
  }

  const handleSell = async (price: number, shares: number) => {
    if (!tradeTarget) return
    const h = tradeTarget.holding
    setTrading(true)
    try {
      await api.sellStock(h.code, shares, price)
      setTradeTarget(null)
      onTradeComplete()
    } catch (e: any) {
      throw new Error(e.message || '卖出失败')
    } finally {
      setTrading(false)
    }
  }

  // 估算涨跌停
  const getLimitPrices = (code: string, price: number) => {
    const clean = code.replace(/^(sh|sz)/, '')
    const rate = clean.startsWith('688') || clean.startsWith('300') ? 0.20 : 0.10
    const prevClose = price / (1 + 0.01)
    return {
      limit_up: Math.round(prevClose * (1 + rate) * 100) / 100,
      limit_down: Math.round(prevClose * (1 - rate) * 100) / 100,
    }
  }

  const totalValue = holdings.reduce((sum, h) => sum + h.current_price * h.shares, 0)
  const totalCost = holdings.reduce((sum, h) => sum + (h.cost || h.buy_price * h.shares), 0)
  const totalProfit = totalValue - totalCost
  const totalProfitPct = totalCost > 0 ? ((totalValue / totalCost - 1) * 100) : 0

  return (
    <div className="card" style={{ marginBottom: 16 }}>
      {/* 头部 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <h3 style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary, #fff)', margin: 0 }}>
          当前持仓
          <span style={{ fontSize: 11, color: 'var(--text-tertiary, #888)', fontWeight: 400, marginLeft: 8 }}>
            {holdings.length} 只
          </span>
        </h3>
        <button
          onClick={onHistoryClick}
          className="btn-ghost"
          style={{ fontSize: 11, padding: '4px 10px' }}
        >
          历史明细
        </button>
      </div>

      {/* 汇总 */}
      {holdings.length > 0 && (
        <div style={{
          display: 'flex', gap: 16, marginBottom: 12, padding: '8px 12px',
          background: 'var(--cell-bg, rgba(255,255,255,0.03))', borderRadius: 8,
        }}>
          <div>
            <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)' }}>持仓市值</div>
            <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary, #fff)', fontFamily: 'monospace' }}>
              ¥{totalValue.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)' }}>持仓成本</div>
            <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary, #aaa)', fontFamily: 'monospace' }}>
              ¥{totalCost.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)' }}>浮动盈亏</div>
            <div style={{
              fontSize: 13, fontWeight: 600, fontFamily: 'monospace',
              color: totalProfit >= 0 ? '#f43f5e' : '#22c55e',
            }}>
              {totalProfit >= 0 ? '+' : ''}¥{totalProfit.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}
              <span style={{ fontSize: 11, marginLeft: 4 }}>
                ({totalProfitPct >= 0 ? '+' : ''}{totalProfitPct.toFixed(2)}%)
              </span>
            </div>
          </div>
        </div>
      )}

      {/* 持仓列表 */}
      {loading ? (
        <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-tertiary, #888)', fontSize: 12 }}>
          加载中...
        </div>
      ) : holdings.length === 0 ? (
        <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-tertiary, #888)', fontSize: 12 }}>
          暂无持仓
        </div>
      ) : (
        <div>
          {holdings.map(h => {
            const ex = getExchange(h.code)
            const profitCls = h.profit_pct >= 0 ? '#f43f5e' : '#22c55e'
            const limits = getLimitPrices(h.code, h.current_price)
            const isActive = tradeTarget?.holding.code === h.code

            return (
              <div key={h.code}>
                <div style={{
                  display: 'flex', alignItems: 'center', gap: 8, padding: '8px 10px',
                  borderRadius: 8,
                  background: isActive ? 'rgba(251,191,36,0.08)' : 'transparent',
                  transition: 'background 0.15s',
                }}>
                  {/* 名称 */}
                  <div style={{ flex: '0 0 auto', minWidth: 72 }}>
                    <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--text-primary, #fff)' }}>{h.name}</div>
                    <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)', fontFamily: 'monospace' }}>
                      {h.code.replace(/^(sh|sz)/, '')}
                      <span className={`ex-${ex}`} style={{ marginLeft: 4, fontSize: 9 }}>
                        {ex === 'sh' ? '沪' : ex === 'bj' ? '北' : '深'}
                      </span>
                    </div>
                  </div>

                  {/* 成交价 → 现价 */}
                  <div style={{ flex: '0 0 auto', textAlign: 'right', minWidth: 80 }}>
                    <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)' }}>
                      成本 ¥{h.buy_price?.toFixed(2)}
                    </div>
                    <div style={{ fontSize: 13, fontWeight: 500, fontFamily: 'monospace', color: 'var(--text-primary, #fff)' }}>
                      ¥{h.current_price?.toFixed(2) ?? '--'}
                    </div>
                  </div>

                  {/* 持仓 */}
                  <div style={{ flex: '0 0 auto', textAlign: 'center', minWidth: 48 }}>
                    <div style={{ fontSize: 12, color: 'var(--text-secondary, #aaa)' }}>
                      {h.shares}股
                    </div>
                    <div style={{ fontSize: 10, color: 'var(--text-tertiary, #888)' }}>
                      {h.buy_date?.slice(5)}
                    </div>
                  </div>

                  {/* 盈亏 */}
                  <div style={{ flex: 1, textAlign: 'right', minWidth: 72 }}>
                    <div style={{ fontSize: 12, fontWeight: 600, fontFamily: 'monospace', color: profitCls }}>
                      {h.profit >= 0 ? '+' : ''}¥{h.profit?.toFixed(0) ?? '0'}
                    </div>
                    <div style={{ fontSize: 11, fontWeight: 500, color: profitCls }}>
                      {h.profit_pct >= 0 ? '+' : ''}{h.profit_pct?.toFixed(2) ?? '0.00'}%
                    </div>
                  </div>

                  {/* 操作按钮 */}
                  <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
                    <button
                      onClick={() => setTradeTarget({ holding: h, mode: 'buy' })}
                      style={{
                        padding: '3px 8px', borderRadius: 6, border: 'none',
                        background: '#f43f5e', color: '#fff', fontSize: 10, fontWeight: 600,
                        cursor: 'pointer', whiteSpace: 'nowrap',
                      }}
                    >
                      买入
                    </button>
                    <button
                      onClick={() => setTradeTarget({ holding: h, mode: 'sell' })}
                      disabled={!h.can_sell}
                      style={{
                        padding: '3px 8px', borderRadius: 6, border: 'none',
                        background: h.can_sell ? '#22c55e' : '#374151',
                        color: h.can_sell ? '#fff' : '#6b7280', fontSize: 10, fontWeight: 600,
                        cursor: h.can_sell ? 'pointer' : 'not-allowed', whiteSpace: 'nowrap',
                      }}
                    >
                      {h.can_sell ? '卖出' : '锁定'}
                    </button>
                  </div>
                </div>

                {/* 买卖浮层 */}
                {tradeTarget?.holding.code === h.code && (
                  <div style={{ padding: '0 10px' }}>
                    <BuySellPanel
                      mode={tradeTarget.mode}
                      stock={{
                        code: h.code,
                        name: h.name,
                        price: h.current_price,
                        ...limits,
                      }}
                      holdings={{
                        shares: h.shares,
                        cost: h.cost || h.buy_price * h.shares,
                        can_sell: h.can_sell,
                      }}
                      onConfirm={tradeTarget.mode === 'buy' ? handleBuy : handleSell}
                      onCancel={() => setTradeTarget(null)}
                      loading={trading}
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
