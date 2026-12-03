// 共享工具函数：交易所识别 + 代码格式化

export function getExchange(code: string): { cls: string; label: string } {
  const raw = (code || '').replace(/^(sh|sz)/, '')
  if (raw.startsWith('60')) return { cls: 'ex-sh', label: '沪' }
  if (raw.startsWith('688')) return { cls: 'ex-kc', label: '科创' }
  if (raw.startsWith('00')) return { cls: 'ex-sz', label: '深' }
  if (raw.startsWith('300') || raw.startsWith('301')) return { cls: 'ex-cy', label: '创业' }
  if (raw.startsWith('8') || raw.startsWith('4')) return { cls: 'ex-bj', label: '北交' }
  return { cls: 'ex-sz', label: '深' }
}

export function stripCode(code: string): string {
  return (code || '').replace(/^(sh|sz)/, '')
}

// 获取涨跌幅限制百分比
export function getPriceLimit(code: string): number {
  const raw = (code || '').replace(/^(sh|sz)/, '')
  return raw.startsWith('688') || raw.startsWith('300') ? 20 : 10
}
