const BASE = '/api'

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`)
  if (!res.ok) throw new Error(`API ${path}: ${res.status}`)
  return res.json()
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) throw new Error(`API ${path}: ${res.status}`)
  return res.json()
}

export const api = {
  snapshot: () => get<import('../types').SnapshotData>('/snapshot'),
  stockDetail: (code: string) => get<import('../types').StockDetail>(`/stock/${code}`),
  forceScreen: (strategy = 'all') => post<{ ok: boolean; count: number }>('/force_screen', { strategy }),
  selectStock: (code: string) => post<{ ok: boolean }>('/select', { code }),

  backtest: () => get<import('../types').BacktestStats>('/backtest'),
  runBacktest: (params: Record<string, unknown>) => post<import('../types').BacktestStats>('/backtest/run', params),

  watchlist: () => get<import('../types').WatchlistItem[]>('/watchlist'),
  addWatch: (code: string, name = '', note = '') => post('/watchlist/add', { code, name, note }),
  removeWatch: (code: string) => post('/watchlist/remove', { code }),

  strategies: () => get<import('../types').StrategyInfo[]>('/strategies'),
  addCustomStrategy: (config: Record<string, unknown>) => post('/strategies/custom', config),

  // 持仓管理
  holdings: () => get<import('../types').Holding[]>('/holdings'),
  buyStock: (code: string, name: string, price: number, shares: number) =>
    post<{ ok: boolean; code: string; shares: number }>('/holdings/buy', { code, name, price, shares }),
  sellStock: (code: string, shares: number, price: number) =>
    post<{ ok: boolean; code: string; remaining: number }>('/holdings/sell', { code, shares, price }),
  tradeHistory: () => get<import('../types').TradeRecord[]>('/holdings/history'),

  // 指数详情
  indexDetail: (code: string) => get<import('../types').IndexDetail>(`/index/${code}`),

  config: () => get<Record<string, unknown>>('/config'),
  updateConfig: (data: Record<string, unknown>) => post('/config', data),

  search: (q: string) => get<{ code: string; name: string; price: number; pct: number }[]>(`/search?q=${encodeURIComponent(q)}`),
  sentiment: () => get<import('../types').SentimentData>('/sentiment'),
  sectors: () => get<import('../types').SectorData[]>('/sectors'),
  logs: () => get<{ logs: string[] }>('/logs'),

  dataDates: () => get<string[]>('/data/dates'),
  syncData: (date?: string) => post('/data/sync', { date }),

  // 新闻流（资讯题材星链）
  newsTopics: (date?: string) => get<NewsTopicsResp>(`/news/topics${date ? `?date=${encodeURIComponent(date)}` : ''}`),
  newsTopic: (id: string) => get<NewsTopic>(`/news/topic/${encodeURIComponent(id)}`),
  newsSync: (date?: string, num = 100) => get<{ ok: boolean; sync: Record<string, unknown> }>(`/news/sync${date ? `?date=${encodeURIComponent(date)}&num=${num}` : `?num=${num}`}`),
  newsTopicStocks: (topic: string, limit = 12) =>
    get<{ topic: string; count: number; stocks: { code: string; name: string; industry: string }[] }>(
      `/news/topic_stocks?topic=${encodeURIComponent(topic)}&limit=${limit}`,
    ),
}

// ---- 新闻流数据类型 ----
export interface NewsItem {
  time: string
  title: string
  source: string
  sentiment: 'pos' | 'neg' | 'neu'
  impact: number
}
export interface NewsTopic {
  id: string
  date: string
  title: string
  heat: number
  catalyst: number
  credibility: number
  score: number
  related_sectors: string[]
  sectors: string[]  // alias for related_sectors
  summary: string
  prev_topic_id?: string | null
  news: NewsItem[]
}
export interface NewsEdge {
  from: string
  to: string
  type: 'cross-date' | 'shared-subtopic'
  weight: number
  sectors?: string[]
}
export interface NewsTopicsResp {
  dates: string[]
  topics: NewsTopic[]
  edges: NewsEdge[]
}
