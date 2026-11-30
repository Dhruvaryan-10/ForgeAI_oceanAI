import { useMemo, useState } from "react"
import { Link } from "react-router-dom"
import { ShowcasePill, StatusPill, ToolPills } from "@/components/badges"
import { AlertTriangle, CheckCircle2, FolderOpen, Plus, Search } from "@/components/icons"
import { DeleteRunButton, StopBuildButton } from "@/components/BuildActions"
import { RunLink, runTransitionName } from "@/components/RunCard"
import { EmptyState, ErrorState } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { useHealth, useRuns } from "@/lib/api"
import { pct, shortDate } from "@/lib/format"
import type { RunSummary } from "@/lib/types"
import { cn } from "@/lib/utils"

const FINISHED = ["done", "failed", "stopped", "incomplete", "expired"]
const isLive = (r: RunSummary) => !FINISHED.includes(r.status)

const FILTERS = [
  { key: "all", label: "All", test: () => true },
  { key: "yours", label: "Your builds", test: (r: RunSummary) => !r.showcase },
  { key: "showcase", label: "Showcase", test: (r: RunSummary) => r.showcase },
  { key: "live", label: "In progress", test: isLive },
] as const
type FilterKey = (typeof FILTERS)[number]["key"]

function Summary({ runs }: { runs: RunSummary[] }) {
  const scored = runs.filter((r) => r.passed != null && r.total)
  const passed = scored.reduce((n, r) => n + (r.passed ?? 0), 0)
  const total = scored.reduce((n, r) => n + (r.total ?? 0), 0)
  const items = [
    { label: "Agents ready to chat", value: String(runs.filter((r) => r.has_agent).length) },
    { label: "Building now", value: String(runs.filter(isLive).length) },
    { label: "Test questions run", value: String(total) },
    { label: "Passed across all runs", value: total ? pct(passed, total) : "n/a" },
  ]
  return (
    <dl className="grid grid-cols-2 overflow-hidden rounded-2xl border bg-card lg:grid-cols-4">
      {items.map((it, i) => (
        <div key={it.label} className={cn("p-5", i % 2 === 1 && "border-l", i >= 2 && "border-t lg:border-t-0", i === 2 && "lg:border-l")}>
          <dt className="text-sm text-muted-foreground">{it.label}</dt>
          <dd className="mt-1 text-3xl font-semibold tracking-[-0.03em] tabular">{it.value}</dd>
        </div>
      ))}
    </dl>
  )
}

function ScoreCell({ run }: { run: RunSummary }) {
  if (run.passed == null || !run.total) return <span className="text-sm text-muted-foreground">No score yet</span>
  const ratio = run.passed / run.total
  return (
    <div className="w-full max-w-40">
      <p className="text-sm">
        <span className="font-semibold tabular">
          {run.passed}/{run.total}
        </span>{" "}
        <span className="text-muted-foreground tabular">({pct(run.passed, run.total)})</span>
      </p>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-fail/25" aria-hidden>
        <div className="h-full rounded-full bg-pass" style={{ width: `${ratio * 100}%` }} />
      </div>
    </div>
  )
}

function RunRow({ run }: { run: RunSummary }) {
  return (
    <li className="scroll-rise-sm flex items-center">
      <RunLink
        run={run}
        className="group flex min-w-0 flex-1 flex-col gap-3 px-5 py-4 transition-colors hover:bg-accent/50 focus-visible:bg-accent/50 xl:grid xl:grid-cols-[minmax(0,2fr)_8.5rem_9.5rem_minmax(0,1.2fr)_6.5rem] xl:items-center xl:gap-6"
      >
        <div className="min-w-0">
          <p className="truncate font-semibold group-hover:text-link" style={{ viewTransitionName: runTransitionName(run.id, "title") }}>
            {run.name}
          </p>
          <p className="mt-0.5 line-clamp-1 text-sm text-muted-foreground">{run.brief || "No brief recorded."}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <StatusPill status={run.status} />
          {run.showcase && <ShowcasePill />}
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3 xl:contents">
          <ScoreCell run={run} />
          <ToolPills tools={run.tools} />
          <span className="text-sm text-muted-foreground tabular xl:text-right">{shortDate(run.created)}</span>
        </div>
      </RunLink>
      {/* Outside the link: a button can't sit inside an anchor. */}
      <div className="w-12 shrink-0 pr-3">
        {isLive(run) ? <StopBuildButton id={run.id} name={run.name} compact /> : !run.showcase && <DeleteRunButton id={run.id} name={run.name} compact />}
      </div>
    </li>
  )
}

const NEEDS_YOU = ["awaiting_answers", "awaiting_approval"]

/** Side panel on wide screens (below the list on smaller ones): what needs you, which models run, how to start. */
function Rail({ runs }: { runs: RunSummary[] }) {
  const { data: health } = useHealth()
  const attention = [...runs.filter((r) => NEEDS_YOU.includes(r.status)), ...runs.filter((r) => r.status === "failed").slice(0, 2)]
  return (
    <aside aria-label="Overview" className="grid content-start gap-5 md:grid-cols-3 2xl:grid-cols-1">
      <section className="rounded-2xl border bg-card p-5">
        <h2 className="font-semibold">Needs you</h2>
        {attention.length === 0 ? (
          <p className="mt-3 flex items-start gap-2 text-sm text-muted-foreground">
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-pass" aria-hidden /> Nothing is waiting for an answer or approval.
          </p>
        ) : (
          <ul className="mt-3 space-y-2">
            {attention.map((r) => {
              const waiting = NEEDS_YOU.includes(r.status)
              return (
                <li key={r.id}>
                  <Link to={waiting ? `/builds/${r.id}` : `/runs/${r.id}`} className="flex items-start gap-2 text-sm hover:text-link">
                    <AlertTriangle className={cn("mt-0.5 size-4 shrink-0", waiting ? "text-partial" : "text-fail")} aria-hidden />
                    <span>
                      <span className="font-medium">{r.name}</span>{" "}
                      <span className="text-muted-foreground">{waiting ? "is waiting for you." : "failed. Open its report."}</span>
                    </span>
                  </Link>
                </li>
              )
            })}
          </ul>
        )}
      </section>

      <section className="rounded-2xl border bg-card p-5">
        <h2 className="font-semibold">Models</h2>
        {health ? (
          <dl className="mt-3 space-y-3 text-sm">
            <div>
              <dt className="text-muted-foreground">The agent answers with</dt>
              <dd className="mt-0.5 font-medium break-all">{health.gen_model}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">The judge is</dt>
              <dd className="mt-0.5 font-medium break-all">{health.judge_model}</dd>
            </div>
            <div>
              <dt className="sr-only">Status</dt>
              <dd className="flex items-center gap-2 text-muted-foreground">
                <span aria-hidden className={cn("size-2 rounded-full", health.llm_reachable ? "bg-pass" : "bg-fail")} />
                {health.llm_reachable ? "Reachable" : health.reason}
              </dd>
            </div>
          </dl>
        ) : (
          <p className="mt-3 text-sm text-muted-foreground">Checking the server…</p>
        )}
      </section>

      <section className="rounded-2xl bg-char p-5 text-ash dark:bg-surface-2 dark:text-foreground">
        <h2 className="font-semibold">Start a build</h2>
        <ol className="mt-3 space-y-1.5 text-sm text-ash/80 dark:text-muted-foreground">
          <li>1. Describe the agent in a paragraph.</li>
          <li>2. Add the documents it may answer from.</li>
          <li>3. Approve the requirements it drafts.</li>
        </ol>
        <Button asChild className="mt-4 w-full rounded-full">
          <Link to="/new">
            <Plus weight="bold" /> New build
          </Link>
        </Button>
      </section>
    </aside>
  )
}

export function Dashboard() {
  const { data: runs, isLoading, error, refetch } = useRuns()
  const [filter, setFilter] = useState<FilterKey>("all")
  const [query, setQuery] = useState("")
  const visible = useMemo(() => {
    const test = FILTERS.find((f) => f.key === filter)!.test
    const q = query.trim().toLowerCase()
    return (runs ?? []).filter((r) => test(r) && (!q || `${r.name} ${r.brief}`.toLowerCase().includes(q)))
  }, [runs, filter, query])

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-6">
        <div>
          <h1 className="text-title">Agents</h1>
          <p className="mt-2 max-w-xl text-muted-foreground">Every build on this server, with its score on the questions it was tested on.</p>
        </div>
        <Button asChild size="lg" className="rounded-full px-5">
          <Link to="/new">
            <Plus weight="bold" /> New build
          </Link>
        </Button>
      </header>

      {isLoading && (
        <div className="space-y-4" aria-busy="true" aria-label="Loading">
          <Skeleton className="h-24 rounded-2xl" />
          <Skeleton className="h-72 rounded-2xl" />
        </div>
      )}
      {error && <ErrorState title="Couldn't load your runs" error={error} action={<Button variant="outline" size="sm" onClick={() => refetch()}>Try again</Button>} />}
      {runs && !runs.length && (
        <EmptyState
          icon={FolderOpen}
          title="No builds yet"
          action={
            <Button asChild>
              <Link to="/new">
                <Plus /> Start your first build
              </Link>
            </Button>
          }
        >
          A build takes a few minutes on a free API tier. Its report and agent will appear here.
        </EmptyState>
      )}

      {runs && runs.length > 0 && (
        <div className="grid gap-8 2xl:grid-cols-[minmax(0,1fr)_21rem]">
          <div className="min-w-0 space-y-8">
          <Summary runs={runs} />

          <section aria-label="Builds" className="overflow-hidden rounded-2xl border bg-card">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b p-3">
              <fieldset className="flex flex-wrap gap-1">
                <legend className="sr-only">Filter builds</legend>
                {FILTERS.map((f) => {
                  const count = runs.filter(f.test).length
                  return (
                    <button
                      key={f.key}
                      type="button"
                      aria-pressed={filter === f.key}
                      onClick={() => setFilter(f.key)}
                      className={cn(
                        "rounded-lg px-3 py-1.5 text-sm transition-colors",
                        filter === f.key ? "bg-char font-medium text-ash dark:bg-ash dark:text-char" : "text-muted-foreground hover:bg-accent hover:text-foreground",
                      )}
                    >
                      {f.label} <span className="tabular opacity-70">{count}</span>
                    </button>
                  )
                })}
              </fieldset>
              <div className="relative w-full sm:w-64">
                <label htmlFor="run-search" className="sr-only">
                  Search builds
                </label>
                <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
                <Input id="run-search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by name or brief" className="h-9 pl-9" />
              </div>
            </div>

            <div aria-hidden className="hidden gap-6 border-b px-5 py-2.5 text-sm text-muted-foreground xl:grid xl:grid-cols-[minmax(0,2fr)_8.5rem_9.5rem_minmax(0,1.2fr)_6.5rem]">
              <span>Agent</span>
              <span>Status</span>
              <span>Score</span>
              <span>Tools</span>
              <span className="text-right">Created</span>
            </div>
            {visible.length ? (
              <ul className="divide-y">
                {visible.map((run) => (
                  <RunRow key={run.id} run={run} />
                ))}
              </ul>
            ) : (
              <p className="px-5 py-10 text-center text-muted-foreground">No builds match. Try another filter or search.</p>
            )}
          </section>
          </div>
          <Rail runs={runs} />
        </div>
      )}
    </div>
  )
}
