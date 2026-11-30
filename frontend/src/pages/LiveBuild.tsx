import { useMutation, useQuery } from "@tanstack/react-query"
import {
  CheckCircle2,
  ChevronDown,
  Circle,
  CircleSlash,
  Clock,
  FileBarChart,
  Hourglass,
  Loader2,
  MessagesSquare,
  PauseCircle,
  XCircle,
} from "@/components/icons"
import { AnimatePresence, m } from "framer-motion"
import { useEffect, useMemo, useRef, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { StatusPill, VerdictPill } from "@/components/badges"
import { DeleteRunButton, StopBuildButton } from "@/components/BuildActions"
import { Counter, EASE } from "@/components/motion"
import { PageSkeleton, ErrorState } from "@/components/states"
import { TopicListEditor } from "@/components/TopicListEditor"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { api } from "@/lib/api"
import { duration } from "@/lib/format"
import type { BuildEvent, BuildSnapshot, StageStatus } from "@/lib/types"
import { useBuildStream, useNow } from "@/lib/useBuildStream"
import { cn } from "@/lib/utils"

const STAGE_LABELS: [string, string, string][] = [
  ["intake", "Intake and groundability", "Reads the documents, drafts requirements, drops unsupported topics"],
  ["generate", "Generate the agent", "System prompt, tools and retrieval settings"],
  ["evals", "Write the eval set", "Validated test cases from the documents"],
  ["calibrate", "Calibrate the judge", "Checks the judge against hand-labelled cases"],
  ["baseline", "Baseline evaluation", "Every case on the first version"],
  ["optimize", "Optimize", "One fix at a time, kept only if the score rises"],
  ["holdout", "Hold-out check", "Cases the optimizer never saw"],
  ["report", "Report", "What passed and what still fails"],
]
const TERMINAL = new Set(["done", "failed", "stopped", "expired"])

function StageIcon({ status }: { status: string }) {
  if (status === "running") return <Loader2 className="size-4 animate-spin text-link" />
  if (status.startsWith("done")) return <CheckCircle2 className="size-4 text-pass" />
  if (status.startsWith("skipped")) return <CircleSlash className="size-4 text-muted-foreground" />
  if (status === "failed") return <XCircle className="size-4 text-fail" />
  if (status.startsWith("stopped") || status === "waiting") return <PauseCircle className="size-4 text-partial" />
  return <Circle className="size-4 text-muted-foreground/50" />
}

function Timeline({ stages, now, waiting }: { stages: Record<string, StageStatus>; now: number; waiting: boolean }) {
  // How far the progress line reaches: the last stage that has started.
  const reached = Math.max(0, ...STAGE_LABELS.map(([key], i) => ((stages[key]?.status ?? "pending") === "pending" ? 0 : i)))
  return (
    <ol className="relative space-y-1" aria-label="Build stages">
      <span aria-hidden className="absolute top-6 bottom-6 left-[21px] w-px bg-border" />
      <m.span
        aria-hidden
        className="absolute top-6 bottom-6 left-[21px] w-px origin-top bg-primary"
        initial={false}
        animate={{ scaleY: reached / (STAGE_LABELS.length - 1) }}
        transition={{ duration: 0.8, ease: EASE }}
      />
      {STAGE_LABELS.map(([key, label, detail]) => {
        const raw = stages[key] ?? { status: "pending" }
        // A stage paused at the human checkpoint isn't running: say it's waiting.
        const s = waiting && raw.status === "running" ? { ...raw, status: "waiting" } : raw
        const running = s.status === "running"
        const seconds = running && s.started ? now / 1000 - s.started : s.seconds
        return (
          <li key={key} className="relative flex gap-4 rounded-xl px-3 py-3">
            {running && <m.span layoutId="stage-running" aria-hidden className="absolute inset-0 rounded-xl bg-primary/6" transition={{ duration: 0.5, ease: EASE }} />}
            <span className="relative z-10 mt-0.5 grid size-5 place-items-center rounded-full bg-card">
              <AnimatePresence mode="popLayout" initial={false}>
                <m.span
                  key={s.status}
                  className="grid place-items-center"
                  initial={{ scale: 0.4, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  exit={{ scale: 0.4, opacity: 0 }}
                  transition={{ type: "spring", stiffness: 420, damping: 24 }}
                >
                  <StageIcon status={s.status} />
                </m.span>
              </AnimatePresence>
            </span>
            <div className="relative min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-3">
                <p className={cn("text-sm font-medium transition-colors duration-500", s.status === "pending" && "text-muted-foreground")}>{label}</p>
                <span className="shrink-0 text-xs text-muted-foreground tabular">
                  {s.status === "pending" ? "" : s.status === "waiting" ? "waiting for you" : s.status.startsWith("skipped") ? "already done" : duration(seconds)}
                  {s.llm_calls ? `, ${s.llm_calls} calls` : ""}
                </span>
              </div>
              <p className="text-[13px] text-muted-foreground">{detail}</p>
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function eventLine(e: BuildEvent): { text: string; tone?: "warn" | "error" | "muted" } | null {
  switch (e.type) {
    case "message":
      return { text: String(e.text ?? "") }
    case "warning":
      return { text: `warning: ${String(e.message ?? "")}`, tone: "warn" }
    case "error":
      return { text: `error: ${String(e.message ?? "")}`, tone: "error" }
    case "wait":
      return { text: `${e.kind === "retry" ? "rate limited" : "throttling"}: waiting ${String(e.seconds)}s (${String(e.detail ?? "")})`, tone: "muted" }
    case "stage_finish":
      return { text: `${String(e.stage)}: ${String(e.status)}`, tone: "muted" }
    case "questions":
      return { text: `${String(e.count)} clarifying question(s) waiting for you`, tone: "warn" }
    case "requirements":
      return { text: "requirements drafted; waiting for your approval", tone: "warn" }
    default:
      return null
  }
}

function LogConsole({ events }: { events: BuildEvent[] }) {
  const [open, setOpen] = useState(true)
  const box = useRef<HTMLDivElement>(null)
  const lines = useMemo(() => events.map(eventLine).filter((l): l is NonNullable<typeof l> => !!l && !!l.text.trim()), [events])
  const count = lines.length
  useEffect(() => {
    // Scroll the log box only; scrollIntoView would also move the page.
    if (open && count && box.current) box.current.scrollTop = box.current.scrollHeight
  }, [count, open])
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="rounded-2xl border bg-card">
      <CollapsibleTrigger className="flex w-full items-center justify-between px-5 py-3 text-sm font-medium">
        Log <span className="text-xs font-normal text-muted-foreground">({lines.length} lines)</span>
        <ChevronDown className={cn("ml-auto size-4 transition-transform", open && "rotate-180")} aria-hidden />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div ref={box} className="max-h-80 overflow-auto border-t px-5 py-3 font-mono text-[12px] leading-relaxed" role="log" aria-live="polite">
          {lines.length === 0 && <p className="text-muted-foreground">Waiting for the first event…</p>}
          {lines.map((l, i) => (
            <m.div
              key={i}
              initial={{ opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.3, ease: EASE }}
              className={cn("whitespace-pre-wrap", l.tone === "warn" && "text-partial", l.tone === "error" && "text-fail", l.tone === "muted" && "text-muted-foreground")}
            >
              {l.text}
            </m.div>
          ))}
        </div>
      </CollapsibleContent>
    </Collapsible>
  )
}

function QuestionsForm({ build }: { build: BuildSnapshot }) {
  const [answers, setAnswers] = useState<string[]>(() => build.questions.map(() => ""))
  const submit = useMutation({ mutationFn: () => api.answer(build.id, answers) })
  return (
    <section className="space-y-5 rounded-2xl border border-partial/40 bg-card p-6" aria-labelledby="q-title">
      <div>
        <h2 id="q-title" className="text-lg font-semibold">A few questions before drafting</h2>
        <p className="mt-1 text-sm text-muted-foreground">Leave any blank and the model chooses a sensible default.</p>
      </div>
      {build.questions.map((q, i) => (
        <div key={i} className="space-y-2">
          <Label htmlFor={`q${i}`}>{q.question}</Label>
          <p className="text-xs text-muted-foreground">Why it matters: {q.why}</p>
          <Textarea id={`q${i}`} rows={2} value={answers[i] ?? ""} onChange={(e) => setAnswers(answers.map((a, j) => (j === i ? e.target.value : a)))} />
        </div>
      ))}
      {submit.error && <ErrorState title="Answers weren't saved" error={submit.error} />}
      <Button onClick={() => submit.mutate()} disabled={submit.isPending}>
        {submit.isPending && <Loader2 className="animate-spin" />} Send answers
      </Button>
    </section>
  )
}

function RequirementsReview({ build }: { build: BuildSnapshot }) {
  const reqs = build.requirements!
  const [answer, setAnswer] = useState(reqs.must_answer_topics)
  const [refuse, setRefuse] = useState(reqs.must_refuse_topics)
  const verdicts = new Map(reqs.groundability?.topics.map((t) => [t.topic.toLowerCase(), t]) ?? [])
  const approve = useMutation({
    mutationFn: async () => {
      await api.editRequirements(build.id, answer.filter((t) => t.trim()), refuse.filter((t) => t.trim()))
      return api.approve(build.id)
    },
  })
  return (
    <section className="space-y-6 rounded-2xl border border-partial/40 bg-card p-6" aria-labelledby="r-title">
      <div>
        <h2 id="r-title" className="text-lg font-semibold">Review the requirements</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          The agent is generated from these. The groundability guard has already moved topics the documents can't support
          to the refuse list.
        </p>
      </div>
      <dl className="grid gap-4 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-muted-foreground">Agent</dt>
          <dd className="font-medium">{reqs.agent_name}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Audience</dt>
          <dd>{reqs.audience}</dd>
        </div>
      </dl>
      {reqs.groundability && (
        <div className="space-y-2">
          <p className="text-sm font-medium">Groundability: {reqs.groundability.summary}</p>
          <ul className="flex flex-wrap gap-2">
            {reqs.groundability.topics.map((t) => (
              <li key={t.topic} className="flex items-center gap-2 rounded-full border px-3 py-1 text-xs">
                {t.topic} <VerdictPill verdict={t.verdict} />
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <TopicListEditor
          label="Must answer"
          items={answer}
          onChange={setAnswer}
          placeholder="Add a subject the documents cover"
          highlight={(item) => (verdicts.get(item.toLowerCase())?.verdict === "partial" ? "partly supported" : null)}
        />
        <TopicListEditor
          label="Must refuse"
          items={refuse}
          onChange={setRefuse}
          placeholder="Add a subject to decline"
          highlight={(item) => (item.includes("not covered by the provided documents") ? "demoted" : null)}
        />
      </div>
      {approve.error && <ErrorState title="Not approved yet" error={approve.error} />}
      <Button onClick={() => approve.mutate()} disabled={approve.isPending || !answer.some((t) => t.trim())}>
        {approve.isPending && <Loader2 className="animate-spin" />} Approve and build the agent
      </Button>
    </section>
  )
}

export function LiveBuild() {
  const { id = "" } = useParams()
  const { data: build, error, isLoading } = useQuery({
    queryKey: ["build", id],
    queryFn: () => api.build(id),
    refetchInterval: (q) => (q.state.data && TERMINAL.has(q.state.data.status) ? false : 5000),
  })
  const { events, tick, ended } = useBuildStream(id)
  const now = useNow()
  const navigate = useNavigate()

  if (isLoading) return <PageSkeleton />
  if (error || !build) {
    return (
      <ErrorState
        title="This build isn't available"
        error={error ?? new Error("Not found")}
        action={
          <Button asChild variant="outline" size="sm">
            <Link to={`/runs/${id}`}>Look for its report instead</Link>
          </Button>
        }
      />
    )
  }

  // Status comes from the ordered status events (authoritative), or the snapshot once the stream
  // has ended. Ticks arrive once a second and can lag a fast transition, so they only drive counters.
  const lastStatus = [...events].reverse().find((e) => e.type === "status")?.status
  const status = ended || typeof lastStatus !== "string" ? build.status : lastStatus
  const calls = Math.max(tick?.llm_calls ?? 0, build.llm_calls)
  const elapsed = tick?.elapsed ?? build.elapsed
  const lastWait = [...events].reverse().find((e) => e.type === "wait")
  const waitLeft = lastWait && typeof lastWait.ts === "number" ? lastWait.ts + Number(lastWait.seconds) - now / 1000 : 0
  const finished = TERMINAL.has(status)
  const logTail = events.map(eventLine).filter(Boolean).slice(-8)

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-3xl">
          <div className="mb-2 flex items-center gap-2">
            <StatusPill status={status} />
            <span className="text-xs text-muted-foreground">{build.auto ? "Automatic" : "Interactive"} build</span>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">{build.requirements?.agent_name ?? "New agent"}</h1>
          <p className="mt-2 line-clamp-3 text-muted-foreground">{build.brief}</p>
        </div>
        <dl className="flex gap-6 text-sm">
          <div>
            <dt className="text-muted-foreground">Elapsed</dt>
            <dd className="text-lg font-semibold tabular">{duration(elapsed)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Model calls</dt>
            <dd className="text-lg font-semibold tabular">
              <Counter value={calls} />
              {build.max_llm_calls ? <span className="text-sm font-normal text-muted-foreground"> / {build.max_llm_calls}</span> : null}
            </dd>
          </div>
          {!finished && (
            <div className="self-center">
              <StopBuildButton id={build.id} name={build.requirements?.agent_name ?? "this build"} />
            </div>
          )}
        </dl>
      </header>

      {waitLeft > 0.5 && !finished && (
        <output className="flex items-center gap-3 rounded-xl border bg-card px-4 py-3 text-sm">
          <Hourglass className="size-4 text-partial" aria-hidden />
          <span>
            {lastWait?.kind === "retry" ? "The provider asked us to slow down." : "Pacing calls to stay inside the per-minute token budget."}{" "}
            Resuming in <span className="tabular">{Math.ceil(waitLeft)}s</span>.
          </span>
        </output>
      )}

      {status === "awaiting_answers" && build.questions.length > 0 && <QuestionsForm key={`q-${build.id}`} build={build} />}
      {status === "awaiting_approval" && build.requirements && <RequirementsReview key={`r-${build.id}`} build={build} />}

      {finished && (
        <section
          className={cn("flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-6", status === "done" ? "border-pass/30 bg-pass/5" : "border-fail/30 bg-fail/5")}
          aria-live="polite"
        >
          <div className="min-w-0">
            <p className="text-lg font-semibold">{status === "done" ? "The agent is ready" : status === "stopped" ? (build.error?.includes("stopped by a person") ? "You stopped this build" : "The build stopped at its call budget") : "The build didn't finish"}</p>
            {build.error && <p className="mt-1 text-sm text-muted-foreground">{build.error}</p>}
            {status !== "done" && logTail.length > 0 && (
              <pre className="mt-3 max-h-40 overflow-auto rounded-lg bg-surface-2/60 p-3 font-mono text-[12px] whitespace-pre-wrap">
                {logTail.map((l) => l!.text).join("\n")}
              </pre>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {build.has_run && (
              <Button asChild size="lg">
                <Link to={`/runs/${build.id}`}>
                  <FileBarChart /> Open report
                </Link>
              </Button>
            )}
            {status === "done" && (
              <Button asChild size="lg" variant="outline">
                <Link to={`/chat/${build.id}`}>
                  <MessagesSquare /> Chat with agent
                </Link>
              </Button>
            )}
            {build.has_run && (
              <DeleteRunButton id={build.id} name={build.requirements?.agent_name ?? "this run"} onDone={() => navigate("/app")} />
            )}
          </div>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <section className="rounded-2xl border bg-card p-3" aria-label="Stages">
          <Timeline stages={build.stages} now={now} waiting={status.startsWith("awaiting")} />
        </section>
        <div className="space-y-4">
          {status === "queued" && (
            <div className="flex items-center gap-3 rounded-xl border bg-card px-4 py-3 text-sm">
              <Clock className="size-4 text-muted-foreground" aria-hidden />
              Waiting for the build in front of this one to finish.
            </div>
          )}
          <LogConsole events={events} />
        </div>
      </div>
    </div>
  )
}
