import { useState, useEffect, useCallback, useRef } from 'react'
import { api } from '../services/api'
import type { SnapshotData, StockDetail, BacktestStats, WatchlistItem, StrategyInfo, Holding, TradeRecord } from '../types'

export function useSnapshot(intervalMs = 5000) {
  const [data, setData] = useState<SnapshotData | null>(null)
  const [loading, setLoading] = useState(true)
  const timer = useRef<ReturnType<typeof setInterval>>()

  const fetch = useCallback(async () => {
    try {
      const snap = await api.snapshot()
      setData(snap)
    } catch (e) {
      console.error('Snapshot fetch error:', e)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetch()
    timer.current = setInterval(fetch, intervalMs)
    return () => { if (timer.current) clearInterval(timer.current) }
  }, [fetch, intervalMs])

  return { data, loading, refresh: fetch }
}

export function useStockDetail(code: string | null) {
  const [detail, setDetail] = useState<StockDetail | null>(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    if (!code) { setDetail(null); return }
    setLoading(true)
    try {
      const d = await api.stockDetail(code)
      setDetail(d)
    } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [code])

  useEffect(() => { load() }, [load])

  return { detail, loading, refresh: load }
}

export function useBacktest() {
  const [stats, setStats] = useState<BacktestStats | null>(null)
  const [loading, setLoading] = useState(false)

  const fetch = useCallback(async () => {
    setLoading(true)
    try {
      const s = await api.backtest()
      setStats(s)
    } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [])

  const run = useCallback(async (params: Record<string, unknown>) => {
    setLoading(true)
    try {
      const s = await api.runBacktest(params)
      setStats(s)
    } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { fetch() }, [fetch])

  return { stats, loading, refresh: fetch, run }
}

export function useWatchlist() {
  const [items, setItems] = useState<WatchlistItem[]>([])
  const [loading, setLoading] = useState(false)

  const fetch = useCallback(async () => {
    setLoading(true)
    try { setItems(await api.watchlist()) } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [])

  const add = useCallback(async (code: string, name = '') => {
    await api.addWatch(code, name)
    await fetch()
  }, [fetch])

  const remove = useCallback(async (code: string) => {
    await api.removeWatch(code)
    await fetch()
  }, [fetch])

  useEffect(() => { fetch() }, [fetch])

  return { items, loading, refresh: fetch, add, remove }
}

export function useStrategies() {
  const [strategies, setStrategies] = useState<StrategyInfo[]>([])
  const [loading, setLoading] = useState(false)

  const fetch = useCallback(async () => {
    setLoading(true)
    try { setStrategies(await api.strategies()) } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [])

  const addCustom = useCallback(async (config: Record<string, unknown>) => {
    await api.addCustomStrategy(config)
    await fetch()
  }, [fetch])

  useEffect(() => { fetch() }, [fetch])

  return { strategies, loading, refresh: fetch, addCustom }
}

export function useHoldings(refreshKey = 0) {
  const [holdings, setHoldings] = useState<Holding[]>([])
  const [loading, setLoading] = useState(false)

  const fetch = useCallback(async () => {
    setLoading(true)
    try { setHoldings(await api.holdings()) } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { fetch() }, [fetch, refreshKey])

  return { holdings, loading, refresh: fetch }
}

export function useTradeHistory() {
  const [records, setRecords] = useState<TradeRecord[]>([])
  const [loading, setLoading] = useState(false)

  const fetch = useCallback(async () => {
    setLoading(true)
    try { setRecords(await api.tradeHistory()) } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [])

  return { records, loading, fetch }
}
