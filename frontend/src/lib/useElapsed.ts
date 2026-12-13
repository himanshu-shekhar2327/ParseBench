import { useEffect, useState } from 'react'

/** Seconds since `startedAt` (a Date.now() value), updated every second; 0 when null. */
export function useElapsedSeconds(startedAt: number | null | undefined): number {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (startedAt == null) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [startedAt])

  return startedAt == null ? 0 : Math.max(0, (now - startedAt) / 1000)
}
