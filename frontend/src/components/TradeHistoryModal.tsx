import { useEffect } from 'react'
import type { TradeRecord } from '../types'

interface TradeHistoryModalProps {
  show: boolean
  onClose: () => void
  records: TradeRecord[]
  loading: boolean
  onLoad: () => void
}

function getExchange(code: string): string {
  const clean = code.replace(/^(sh|sz)/, '')
  if (clean.startsWith('6') || clean.startsWith('9')) return 'sh'
  if (clean.startsWith('8') || clean.startsWith('4')) return 'bj'
  return 'sz'
}

export default function TradeHistoryModal({ show, onClose, records, loading, onLoad }: TradeHistoryModalProps) {
  useEffect(() => {
    if (show) onLoad()
  }, [show])

  if (!show) return null

  return (
    <div
      style={{
        position: 'fixed', inset: 0, zIndex: 1000,
        background: 'rgba(0,0,0,0.6)', backdropFilter: 'blur(4px)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}
      onClick={onClose}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          width: '90%', maxWidth: 680, maxHeight: '80vh',
          background: 'var(--panel-bg, rgba(15,15,20,0.95))',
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
          <h3 style={{ fontSize: 16, fontWeight: 600, color: 'var(--text-primary, #fff)', margin: 0 }}>
            历史持仓明细
          </h3>
          <button
            onClick={onClose}
            style={{
              background: 'none', border: 'none', color: 'var(--text-secondary, #aaa)',
              fontSize: 20, cursor: 'pointer', lineHeight: 1,
            }}
          >
            ×
          </button>
        </div>

        {/* 内容 */}
        <div style={{ overflow: 'auto', maxHeight: 'calc(80vh - 60px)', padding: '0 20px 16px' }}>
          {loading ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-tertiary, #888)', fontSize: 12 }}>
              加载中...
            </div>
          ) : records.length === 0 ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-tertiary, #888)', fontSize: 12 }}>
              暂无交易记录
            </div>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border, rgba(255,255,255,0.06))' }}>
                  <th style={{ padding: '10px 8px', textAlign: 'left', color: 'var(--text-tertiary, #888)', fontWeight: 400, fontSize: 11 }}>日期</th>
                  <th style={{ padding: '10px 8px', textAlign: 'left', color: 'var(--text-tertiary, #888)', fontWeight: 400, fontSize: 11 }}>名称</th>
                  <th style={{ padding: '10px 8px', textAlign: 'left', color: 'var(--text-tertiary, #888)', fontWeight: 400, fontSize: 11 }}>代码</th>
                  <th style={{ padding: '10px 8px', textAlign: 'center', color: 'var(--text-tertiary, #888)', fontWeight: 400, fontSize: 11 }}>操作</th>
                  <th style={{ padding: '10px 8px', textAlign: 'right', color: 'var(--text-tertiary, #888)', fontWeight: 400, fontSize: 11 }}>价格</th>
                  <th style={{ padding: '10px 8px', textAlign: 'right', color: 'var(--text-tertiary, #888)', fontWeight: 400, fontSize: 11 }}>数量(股)</th>
                  <th style={{ padding: '10px 8px', textAlign: 'right', color: 'var(--text-tertiary, #888)', fontWeight: 400, fontSize: 11 }}>金额</th>
                </tr>
              </thead>
              <tbody>
                {records.map(r => {
                  const ex = getExchange(r.code)
                  const isBuy = r.action === 'buy'
                  return (
                    <tr key={r.id} style={{ borderBottom: '1px solid var(--border, rgba(255,255,255,0.03))' }}>
                      <td style={{ padding: '8px', color: 'var(--text-secondary, #aaa)', fontFamily: 'monospace', fontSize: 11 }}>
                        {r.date}
                      </td>
                      <td style={{ padding: '8px', color: 'var(--text-primary, #fff)', fontSize: 12 }}>
                        {r.name}
                      </td>
                      <td style={{ padding: '8px', color: 'var(--text-tertiary, #888)', fontFamily: 'monospace', fontSize: 11 }}>
                        {r.code?.replace(/^(sh|sz)/, '')}
                        <span className={`ex-${ex}`} style={{ marginLeft: 3, fontSize: 9 }}>
                          {ex === 'sh' ? '沪' : ex === 'bj' ? '北' : '深'}
                        </span>
                      </td>
                      <td style={{ padding: '8px', textAlign: 'center' }}>
                        <span style={{
                          fontSize: 10, fontWeight: 600, padding: '1px 6px', borderRadius: 4,
                          background: isBuy ? 'rgba(244,63,94,0.15)' : 'rgba(34,197,94,0.15)',
                          color: isBuy ? '#f43f5e' : '#22c55e',
                        }}>
                          {isBuy ? '买入' : '卖出'}
                        </span>
                      </td>
                      <td style={{ padding: '8px', textAlign: 'right', fontFamily: 'monospace', color: 'var(--text-primary, #fff)', fontSize: 12 }}>
                        ¥{r.price?.toFixed(2) ?? '--'}
                      </td>
                      <td style={{ padding: '8px', textAlign: 'right', fontFamily: 'monospace', color: 'var(--text-secondary, #aaa)', fontSize: 12 }}>
                        {r.shares?.toLocaleString()}
                      </td>
                      <td style={{ padding: '8px', textAlign: 'right', fontFamily: 'monospace', fontSize: 12,
                        color: isBuy ? '#f43f5e' : '#22c55e' }}>
                        {isBuy ? '-' : '+'}¥{r.amount?.toLocaleString('zh-CN', { minimumFractionDigits: 0 })}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  )
}
