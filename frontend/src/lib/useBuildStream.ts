import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import type { BuildEvent } from "./types"

const REFRESH_ON = new Set(["status", "stage_start", "stage_finish", "questions", "requirements", "finished", "error"])
const LOG_TYPES = ["message", "warning", "error", "wait", "status", "stage_start", "stage_finish", "questions", "requirements", "finished"]

export interface Tick {
  status: string
  llm_calls: number
  elapsed: number
  queue_waiting: number
}

/**
 * Subscribes to /api/builds/:id/events (Server-Sent Events). EventSource reconnects on its own
 * and sends Last-Event-ID, so the server resumes where the stream broke. Structural events
 * invalidate the build snapshot query; everything is also kept as a log.
 */
export function useBuildStream(id: string) {
  const queryClient = useQueryClient()
  // State is tagged with the build id, so switching builds starts clean without resetting in the effect.
  const [stream, setStream] = useState<{ id: string; events: BuildEvent[]; ended: boolean }>({ id, events: [], ended: false })
  const [tick, setTick] = useState<Tick | null>(null)
  const [connected, setConnected] = useState(false)
  const current = stream.id === id ? stream : { id, events: [], ended: false }

  useEffect(() => {
    if (!id) return
    const source = new EventSource(`/api/builds/${encodeURIComponent(id)}/events`)
    const seen = new Set<number>()

    const onEvent = (e: MessageEvent<string>) => {
      try {
        const data = JSON.parse(e.data) as BuildEvent
        if (typeof data.id === "number") {
          if (seen.has(data.id)) return
          seen.add(data.id)
        }
        setStream((prev) => {
          const events = prev.id === id ? prev.events : []
          const next = events.length > 1500 ? [...events.slice(-1200), data] : [...events, data]
          return { id, events: next, ended: prev.id === id && prev.ended }
        })
        if (REFRESH_ON.has(data.type)) void queryClient.invalidateQueries({ queryKey: ["build", id] })
        if (data.type === "finished") void queryClient.invalidateQueries({ queryKey: ["runs"] })
      } catch {
        /* ignore a malformed frame */
      }
    }
    LOG_TYPES.forEach((t) => source.addEventListener(t, onEvent))
    source.addEventListener("tick", (e) => {
      try {
        setTick(JSON.parse((e as MessageEvent<string>).data) as Tick)
      } catch {
        /* ignore */
      }
    })
    source.addEventListener("end", () => {
      setStream((prev) => ({ id, events: prev.id === id ? prev.events : [], ended: true }))
      source.close()
      void queryClient.invalidateQueries({ queryKey: ["build", id] })
    })
    source.onopen = () => setConnected(true)
    source.onerror = () => setConnected(false)
    return () => source.close()
  }, [id, queryClient])

  return { events: current.events, tick, ended: current.ended, connected }
}

/** Re-renders every `ms` so elapsed timers move. */
export function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), ms)
    return () => window.clearInterval(t)
  }, [ms])
  return now
}
