import { useState, useMemo } from 'react'

interface BuySellPanelProps {
  mode: 'buy' | 'sell'
  stock: { code: string; name: string; price: number; limit_up?: number; limit_down?: number }
  holdings?: { shares: number; cost: number; can_sell: boolean }
  onConfirm: (price: number, shares: number) => Promise<void>
  onCancel: () => void
  loading?: boolean
}

const LOT_SIZE = 100

export default function BuySellPanel({ mode, stock, holdings, onConfirm, onCancel, loading }: BuySellPanelProps) {
  const maxShares = mode === 'sell' ? (holdings?.shares || 0) : 999999
  const [lots, setLots] = useState(1)
  const [price, setPrice] = useState(stock.price || 0)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const shares = lots * LOT_SIZE
  const amount = price * shares
  const isBuy = mode === 'buy'

  // 涨跌停验证
  const priceValid = useMemo(() => {
    if (price <= 0) return false
    if (stock.limit_down && price < stock.limit_down) return false
    if (stock.limit_up && price > stock.limit_up) return false
    return true
  }, [price, stock.limit_up, stock.limit_down])

  // T+1 验证
  const canTrade = mode === 'buy' ? true : (holdings?.can_sell ?? true)

  const handleSubmit = async () => {
    setError('')
    if (!priceValid) {
      setError(`价格超出涨跌停范围（跌停: ¥${stock.limit_down?.toFixed(2) || '--'} / 涨停: ¥${stock.limit_up?.toFixed(2) || '--'}）`)
      return
    }
    if (shares <= 0) {
      setError('买入数量必须大于0')
      return
    }
    if (!canTrade && mode === 'sell') {
      setError('T+1规则：今日买入的股票需次日方可卖出')
      return
    }
    if (mode === 'sell' && shares > (holdings?.shares || 0)) {
      setError(`可卖数量不足，当前持有 ${holdings?.shares || 0} 股`)
      return
    }
    setSubmitting(true)
    try {
      await onConfirm(price, shares)
    } catch (e: any) {
      setError(e.message || '操作失败')
      setSubmitting(false)
    }
  }

  const cleanCode = stock.code?.replace(/^(sh|sz)/, '') || ''

  return (
    <div style={{
      background: 'var(--panel-bg, rgba(255,255,255,0.03))',
      backdropFilter: 'blur(20px)',
      border: '1px solid var(--border, rgba(255,255,255,0.06))',
      borderRadius: 12,
      padding: '16px 20px',
      marginTop: 8,
      maxWidth: 360,
      boxShadow: '0 8px 32px rgba(0,0,0,0.3)',
    }}>
      {/* 头部 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
        <div>
          <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--text-primary, #fff)' }}>{stock.name}</span>
          <span style={{ fontSize: 11, color: 'var(--text-tertiary, #888)', marginLeft: 8 }}>{cleanCode}</span>
        </div>
        <span style={{
          fontSize: 10, fontWeight: 600, padding: '2px 8px', borderRadius: 4,
          background: isBuy ? 'rgba(244,63,94,0.15)' : 'rgba(34,197,94,0.15)',
          color: isBuy ? '#f43f5e' : '#22c55e',
        }}>
          {isBuy ? '买入' : '卖出'}
        </span>
      </div>

      {/* 价格输入 */}
      <div style={{ marginBottom: 10 }}>
        <label style={{ fontSize: 11, color: 'var(--text-tertiary, #888)', display: 'block', marginBottom: 4 }}>
          {isBuy ? '买入价格' : '卖出价格'}
        </label>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <span style={{ fontSize: 13, color: 'var(--text-secondary, #aaa)' }}>¥</span>
          <input
            type="number"
            step="0.01"
            min="0"
            value={price || ''}
            onChange={e => setPrice(parseFloat(e.target.value) || 0)}
            style={{
              flex: 1, background: 'var(--input-bg, rgba(255,255,255,0.05))',
              border: `1px solid ${priceValid ? 'var(--border, rgba(255,255,255,0.08))' : 'rgba(244,63,94,0.5)'}`,
              borderRadius: 6, padding: '6px 10px', fontSize: 14,
              color: 'var(--text-primary, #fff)', outline: 'none',
              fontFamily: 'monospace',
            }}
          />
        </div>
        {!priceValid && (
          <div style={{ fontSize: 10, color: '#f43f5e', marginTop: 2 }}>
            价格须在跌停({stock.limit_down?.toFixed(2) || '--'})~涨停({stock.limit_up?.toFixed(2) || '--'})之间
          </div>
        )}
      </div>

      {/* 数量输入 */}
      <div style={{ marginBottom: 10 }}>
        <label style={{ fontSize: 11, color: 'var(--text-tertiary, #888)', display: 'block', marginBottom: 4 }}>
          数量（手，1手=100股）
        </label>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <input
            type="number"
            step="1"
            min="1"
            max={Math.floor(maxShares / LOT_SIZE)}
            value={lots || ''}
            onChange={e => setLots(Math.max(1, parseInt(e.target.value) || 1))}
            style={{
              width: 80, background: 'var(--input-bg, rgba(255,255,255,0.05))',
              border: '1px solid var(--border, rgba(255,255,255,0.08))',
              borderRadius: 6, padding: '6px 10px', fontSize: 14,
              color: 'var(--text-primary, #fff)', outline: 'none',
              fontFamily: 'monospace', textAlign: 'center',
            }}
          />
          <span style={{ fontSize: 12, color: 'var(--text-secondary, #aaa)' }}>
            = {shares.toLocaleString()} 股
          </span>
        </div>
      </div>

      {/* 金额预估 */}
      <div style={{
        background: 'var(--cell-bg, rgba(255,255,255,0.03))',
        borderRadius: 8, padding: '10px 12px', marginBottom: 10,
        display: 'flex', justifyContent: 'space-between',
      }}>
        <span style={{ fontSize: 12, color: 'var(--text-secondary, #aaa)' }}>
          {isBuy ? '预计买入金额' : '预计回款'}
        </span>
        <span style={{
          fontSize: 15, fontWeight: 700, fontFamily: 'monospace',
          color: isBuy ? '#f43f5e' : '#22c55e',
        }}>
          ¥{amount.toLocaleString('zh-CN', { minimumFractionDigits: 2 })}
        </span>
      </div>

      {/* 持仓信息（卖出时显示） */}
      {mode === 'sell' && holdings && (
        <div style={{ fontSize: 11, color: 'var(--text-tertiary, #888)', marginBottom: 10 }}>
          当前持有 <b style={{ color: 'var(--text-primary, #fff)' }}>{holdings.shares}</b> 股
          （成本 ¥{holdings.cost?.toFixed(2) || '--'}）
          {!canTrade && <span style={{ color: '#f43f5e', marginLeft: 8 }}>⚠ T+1锁定中</span>}
        </div>
      )}

      {/* 错误提示 */}
      {error && (
        <div style={{
          fontSize: 11, color: '#f43f5e', background: 'rgba(244,63,94,0.08)',
          borderRadius: 6, padding: '6px 10px', marginBottom: 10,
        }}>
          {error}
        </div>
      )}

      {/* 按钮 */}
      <div style={{ display: 'flex', gap: 8 }}>
        <button
          onClick={onCancel}
          disabled={submitting}
          style={{
            flex: 1, padding: '8px 16px', borderRadius: 8,
            background: 'var(--btn-ghost-bg, rgba(255,255,255,0.04))',
            border: '1px solid var(--border, rgba(255,255,255,0.08))',
            color: 'var(--text-secondary, #aaa)', fontSize: 12,
            cursor: submitting ? 'not-allowed' : 'pointer',
          }}
        >
          取消
        </button>
        <button
          onClick={handleSubmit}
          disabled={submitting || loading || !canTrade}
          style={{
            flex: 1, padding: '8px 16px', borderRadius: 8,
            background: isBuy ? '#f43f5e' : '#22c55e',
            border: 'none', color: '#fff', fontSize: 12, fontWeight: 600,
            cursor: (submitting || loading || !canTrade) ? 'not-allowed' : 'pointer',
            opacity: (submitting || loading || !canTrade) ? 0.6 : 1,
          }}
        >
          {submitting ? '处理中...' : `确认${isBuy ? '买入' : '卖出'}`}
        </button>
      </div>
    </div>
  )
}
