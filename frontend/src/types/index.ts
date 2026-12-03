export interface Candidate {
  code: string
  name: string
  price: number
  pct: number
  amplitude: number
  turnover: number
  volume_ratio: number
  float_mv: number
  high: number
  low: number
  amount: number
  industry: string
  score: number
  signal: string
  strategy: string
  reasons: string[]
  factors: Record<string, number>
  market_pct: number
  ma_values: Record<string, number>
}

export interface IndexQuote {
  code: string
  name: string
  price: number
  pct: number
  change: number
  volume?: number
  amount?: number
  amplitude?: number
  high?: number
  low?: number
  open?: number
  prev_close?: number
}

export interface IndexDetail {
  code: string
  name: string
  price: number
  pct: number
  change: number
  kline: { date: string; open: number; close: number; high: number; low: number; volume: number }[]
  fund_flow: {
    main_net: number
    super_large_net: number
    large_net: number
    medium_net: number
    small_net: number
  }
}

export interface KlineBar {
  date: string
  open: number
  high: number
  low: number
  close: number
  volume: number
  pct: number
}

export interface IntradayBar {
  t: string
  o: number
  h: number
  l: number
  c: number
  v: number
}

export interface IndicatorData {
  macd?: { dif: number[]; dea: number[]; macd: number[]; dates: string[] }
  kdj?: { k: number[]; d: number[]; j: number[]; dates: string[] }
  rsi?: { rsi: number[]; dates: string[] }
  boll?: { upper: (number | null)[]; mid: (number | null)[]; lower: (number | null)[]; dates: string[] }
  wr?: { wr: number[]; dates: string[] }
}

export interface StockDetail {
  code: string
  name: string
  price: number
  pct: number
  prev_close: number
  open: number
  high: number
  low: number
  amplitude: number
  turnover: number
  volume_ratio: number
  float_mv: number
  amount: number
  limit_up: number
  limit_down: number
  industry: string
  sector: string
  total_mv: number
  total_shares: number
  float_shares: number
  score: number
  signal: string
  market_pct: number
  passed: boolean
  fail_reason: string
  kline: KlineBar[]
  intraday: IntradayBar[]
  indicators: IndicatorData | null
  strategy_scores: Record<string, { score: number; signal: string; reasons: string[] }>
  factors: Record<string, number>
  reasons: string[]
}

export interface SentimentData {
  up_count: number
  down_count: number
  flat_count: number
  limit_up_count: number
  limit_down_count: number
  up_ratio: number
  update_time: string
}

export interface SectorData {
  code: string
  name: string
  pct: number
  lead_stock: string
  lead_pct: number
  stock_count: number
}

export interface BacktestStats {
  total_trades: number
  win_trades: number
  win_rate: number
  avg_return: number
  max_return: number
  max_loss: number
  sharpe_ratio: number
  max_drawdown: number
  profit_factor: number
  total_return: number
  annual_return: number
  win_streak: number
  loss_streak: number
  equity_curve: { date: string; equity: number; return: number }[]
  daily_returns: { date: string; return: number; trades: number }[]
  trades: BacktestTrade[]
}

export interface BacktestTrade {
  date: string
  code: string
  name: string
  buy_price: number
  sell_date: string
  sell_price: number
  return_pct: number
  is_win: boolean
  strategy: string
  signal: string
}

export interface StrategyInfo {
  name: string
  description: string
  category: string
  params: Record<string, unknown>
}

export interface SnapshotData {
  server_time: string
  phase: string
  phase_label: string
  indices: Record<string, IndexQuote>
  candidates: Candidate[]
  overnight_picks: Candidate[]
  overnight_date: string
  last_screen_time: string
  last_screen_tag: string
  selected: string | null
  sentiment: SentimentData
  sectors: SectorData[]
  strategies: StrategyInfo[]
  logs: string[]
}

export interface WatchlistItem {
  code: string
  name: string
  price: number
  pct: number
  change: number
  turnover: number
  volume_ratio: number
  note: string
}

export interface Holding {
  code: string
  name: string
  buy_price: number
  buy_date: string
  shares: number
  cost: number
  current_price: number
  pct: number
  change?: number
  profit: number
  profit_pct: number
  can_sell: boolean
}

export interface TradeRecord {
  id: number
  code: string
  name: string
  action: 'buy' | 'sell'
  price: number
  shares: number
  amount: number
  date: string
  timestamp: string
}

export const SIGNAL_MAP: Record<string, { label: string; color: string }> = {
  strong_buy: { label: '强烈买入', color: '#f43f5e' },
  buy: { label: '买入', color: '#fb923c' },
  watch: { label: '关注', color: '#fbbf24' },
  weak: { label: '弱', color: '#6b7280' },
}
