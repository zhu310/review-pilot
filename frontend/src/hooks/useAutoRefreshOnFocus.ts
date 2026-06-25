import { useCallback, useEffect, useRef } from 'react'

export function useAutoRefreshOnFocus(load: () => Promise<void> | void, intervalMs = 12000) {
  const runningRef = useRef(false)

  const refresh = useCallback(async () => {
    if (runningRef.current) return
    runningRef.current = true
    try {
      await load()
    } finally {
      runningRef.current = false
    }
  }, [load])

  useEffect(() => {
    refresh()
    const onFocus = () => refresh()
    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') refresh()
    }
    window.addEventListener('focus', onFocus)
    document.addEventListener('visibilitychange', onVisibilityChange)
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') refresh()
    }, intervalMs)
    return () => {
      window.removeEventListener('focus', onFocus)
      document.removeEventListener('visibilitychange', onVisibilityChange)
      window.clearInterval(timer)
    }
  }, [intervalMs, refresh])

  return refresh
}
