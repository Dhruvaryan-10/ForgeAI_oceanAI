import { useQueryClient } from "@tanstack/react-query"
import type { MouseEvent, ReactNode } from "react"
import { flushSync } from "react-dom"
import { Link, useNavigate } from "react-router-dom"
import { api } from "@/lib/api"
import { RunReportPage } from "@/lib/pages"
import type { RunSummary } from "@/lib/types"

const FINISHED = ["done", "failed", "stopped", "incomplete", "expired"]

/** View-transition name shared by a run's card and its report header, so one morphs into the other. */
export const runTransitionName = (id: string, part: string) => `run-${part}-${id.replace(/[^a-zA-Z0-9_-]/g, "-")}`

/**
 * A link to a run that warms the report (code + data) on hover, then navigates inside a View
 * Transition so the card morphs into the report header. Falls back to a plain link.
 */
export function RunLink({ run, className, children }: { run: RunSummary; className?: string; children: ReactNode }) {
  const live = !FINISHED.includes(run.status)
  const to = live ? `/builds/${run.id}` : `/runs/${run.id}`
  const qc = useQueryClient()
  const navigate = useNavigate()
  const load = () =>
    Promise.all([RunReportPage.preload(), qc.ensureQueryData({ queryKey: ["run", run.id], queryFn: () => api.run(run.id) })])
  const warm = () => {
    if (!live) load().catch(() => undefined)
  }
  const onClick = async (e: MouseEvent<HTMLAnchorElement>) => {
    const plain = e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0
    if (live || plain || !document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return
    e.preventDefault()
    // Wait briefly for the report so the transition lands on real content, not a skeleton.
    await Promise.race([load().catch(() => undefined), new Promise((r) => setTimeout(r, 700))])
    document.startViewTransition(() => flushSync(() => navigate(to)))
  }
  return (
    <Link
      to={to}
      onPointerEnter={warm}
      onFocus={warm}
      onClick={onClick}
      className={className}
      style={{ viewTransitionName: runTransitionName(run.id, "card") }}
    >
      {children}
    </Link>
  )
}
