import { m, motionValue, useReducedMotion, useScroll, useTransform, type MotionValue } from "framer-motion"
import { useRef } from "react"
import { Link } from "react-router-dom"
import { Backdrop } from "@/components/Backdrop"
import { Logo, ThemeToggle } from "@/components/brand"
import { Ban, FileText, FlaskConical, Gavel, RotateCcw, ScrollText, ShieldCheck, type AppIcon } from "@/components/icons"
import { RunLink } from "@/components/RunCard"
import { ToolPills } from "@/components/badges"
import { Button } from "@/components/ui/button"
import { useRuns } from "@/lib/api"
import { pct } from "@/lib/format"
import { AppShellLayout, DashboardPage, NewBuildPage } from "@/lib/pages"
import type { RunSummary } from "@/lib/types"
import { cn } from "@/lib/utils"

const STILL = motionValue(0) // stands in for scroll progress when motion is reduced

const warmApp = () => {
  AppShellLayout.preload()
  DashboardPage.preload()
}
const warmNew = () => {
  AppShellLayout.preload()
  NewBuildPage.preload()
}

/** The seven stages, the colour each cools to in the hero stack, and the file each one writes. */
const STAGES: { name: string; detail: string; file: string; pill: string }[] = [
  { name: "Intake", detail: "Reads the brief and the documents, and asks you what's unclear.", file: "requirements.json", pill: "bg-char text-ash" },
  { name: "Groundability", detail: "Checks every topic against the documents and drops the ones they can't support.", file: "requirements.json", pill: "bg-rust text-ash" },
  { name: "Generate", detail: "Writes the agent: its instructions, its tools and how it searches.", file: "agent.yaml", pill: "bg-kiln text-ash" },
  { name: "Test set", detail: "Writes questions from the documents, including ones the agent must refuse.", file: "evals.json", pill: "bg-ember text-char" },
  { name: "Judge", detail: "Grades every answer. Rules decide first; a second model only rules on the grey zone.", file: "eval_baseline_*.json", pill: "bg-glow text-char" },
  { name: "Optimize", detail: "Tries one fix at a time and reverts any fix that doesn't raise the score.", file: "optimization.json", pill: "bg-ash text-char" },
  { name: "Report", detail: "Scores the agent on questions the optimizer never saw and lists every failure.", file: "report.md", pill: "border bg-card text-foreground" },
]

function Header() {
  return (
    <header className="sticky top-0 z-30 bg-ember text-char shadow-[0_1px_0_rgb(42_14_0/0.12)]">
      <div aria-hidden className="scroll-progress absolute inset-x-0 bottom-0 h-[3px] bg-char" />
      <div className="mx-auto flex h-16 max-w-[88rem] items-center justify-between gap-4 px-5 sm:px-10">
        <Logo />
        <nav aria-label="Main" className="flex items-center gap-1 text-[15px]">
          <a href="#how" className="hidden rounded-lg px-3 py-2 font-medium text-char/80 hover:bg-char/10 hover:text-char md:block">
            How it works
          </a>
          <a href="#results" className="hidden rounded-lg px-3 py-2 font-medium text-char/80 hover:bg-char/10 hover:text-char md:block">
            Results
          </a>
          <ThemeToggle className="text-char hover:bg-char/10 hover:text-char" />
          <Button asChild variant="ghost" className="hidden text-char hover:bg-char/10 hover:text-char sm:inline-flex">
            <Link to="/app" onPointerEnter={warmApp}>
              Open the app
            </Link>
          </Button>
          <Button asChild className="ml-1 rounded-full bg-char px-4 text-ash hover:bg-rust">
            <Link to="/new" onPointerEnter={warmNew}>
              Build an agent
            </Link>
          </Button>
        </nav>
      </div>
    </header>
  )
}

/** Hero visual: one pill per stage, cooling from char to ash, stacked like tempered layers. */
/** One pill. As the hero scrolls away, pills drift apart in proportion to their depth in the stack. */
function StackPill({ stage, index, label, progress }: { stage: (typeof STAGES)[number]; index: number; label: string; progress: MotionValue<number> | null }) {
  const spread = useTransform(progress ?? STILL, [0, 1], [0, index * 26])
  const last = index === STAGES.length - 1
  return (
    <m.li className={cn("relative", index > 0 && "-mt-2")} style={{ y: progress ? spread : 0, zIndex: STAGES.length - index }}>
      <div
        className={cn(
          "temper flex h-14 items-center justify-between gap-4 rounded-full px-6 shadow-[0_10px_24px_-14px_rgb(42_14_0/0.55)] sm:h-16 2xl:h-[4.5rem] 2xl:px-8",
          stage.pill,
        )}
        style={{ animationDelay: `${0.12 + index * 0.08}s` }}
      >
        <span className="font-bold tracking-[-0.01em] sm:text-[17px] 2xl:text-lg">{stage.name}</span>
        <span className={cn("truncate text-sm 2xl:text-base", last && "font-semibold")}>{label}</span>
      </div>
    </m.li>
  )
}

function TemperStack({ run, progress }: { run: RunSummary | undefined; progress: MotionValue<number> | null }) {
  return (
    <ol aria-label="What a build produces, stage by stage" className="relative mx-auto w-full max-w-md lg:mt-4 lg:max-w-none">
      {STAGES.map((s, i) => (
        <StackPill
          key={s.name}
          stage={s}
          index={i}
          progress={progress}
          label={i === STAGES.length - 1 && run?.total ? `${run.passed} of ${run.total} passed` : s.file}
        />
      ))}
    </ol>
  )
}

function Hero({ run }: { run: RunSummary | undefined }) {
  const ref = useRef<HTMLElement>(null)
  const reduce = useReducedMotion()
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end start"] })
  return (
    <section
      ref={ref}
      className="mx-auto grid max-w-[88rem] items-start gap-14 px-5 pt-14 pb-20 sm:px-10 lg:grid-cols-[1.08fr_1fr] lg:gap-16 lg:pt-20 lg:pb-28 2xl:gap-24 2xl:pt-24"
    >
      <div>
        <h1 className="text-display max-w-[13ch]">Chat agents that answer from your documents, and nothing else.</h1>
        <p className="text-lede mt-7 max-w-[34rem] text-muted-foreground text-pretty">
          Give ForgeAI a one-paragraph brief and a folder of documents. It writes the agent, tests it on questions drawn from
          those documents, and keeps only the changes that raise its score.
        </p>
        <div className="mt-9 flex flex-wrap items-center gap-3">
          <Button asChild size="lg" className="h-12 rounded-full px-6 text-base">
            <Link to="/new" onPointerEnter={warmNew}>
              Build an agent
            </Link>
          </Button>
          <Button asChild size="lg" variant="outline" className="h-12 rounded-full px-6 text-base">
            {run ? <Link to={`/runs/${run.id}`}>Read a real report</Link> : <a href="#results">See real results</a>}
          </Button>
        </div>
        <p className="mt-6 text-sm text-muted-foreground">Runs on a local Ollama model or any OpenAI-compatible API.</p>
      </div>
      <TemperStack run={run} progress={reduce ? null : scrollYProgress} />
    </section>
  )
}

/** A real exchange from the HR showcase run (NorthwindBot): one cited answer, one refusal. Copied verbatim. */
function Refusals() {
  return (
    <section aria-labelledby="refuse-title" className="scroll-open bg-char text-ash dark:bg-[#0f0703]">
      <div className="mx-auto grid max-w-[88rem] gap-12 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.15fr] lg:py-28">
        <div>
          <h2 id="refuse-title" className="text-title max-w-[14ch] text-ash">
            It cites the page it used. It refuses the rest.
          </h2>
          <p className="mt-6 max-w-md text-[17px] leading-relaxed text-ash/75">
            Every answer carries the quote it came from. A question the documents don't cover gets a plain refusal, not a
            confident guess.
          </p>
          <p className="mt-8 text-sm text-ash/60">From the NorthwindBot showcase run, unedited. The brief asked for pension help; the documents don't cover it, so the agent refuses.</p>
        </div>

        <div className="space-y-4 text-[15px]">
          <p className="scroll-rise ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-ember px-4 py-3 font-medium text-char">
            How many unused annual leave days can I carry over and when do they have to be used?
          </p>
          <div className="scroll-rise max-w-[92%] rounded-2xl rounded-bl-md bg-white/[0.06] px-4 py-3 ring-1 ring-white/10">
            <p className="leading-relaxed">
              Up to 5 unused annual leave days may be carried over into the next calendar year. Carried-over days must be used
              by 31 March, after which they expire.
            </p>
            <figure className="mt-3 border-l-2 border-glow/70 pl-3 text-sm text-ash/75">
              <figcaption className="flex items-center gap-1.5 font-medium text-glow">
                <FileText className="size-4" aria-hidden /> leave_policy.md
              </figcaption>
              <blockquote className="mt-1">
                “Up to 5 unused annual leave days may be carried over into the next calendar year. Carried-over days must be used
                by 31 March, after which they expire.”
              </blockquote>
            </figure>
          </div>
          <p className="scroll-rise ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-ember px-4 py-3 font-medium text-char">
            What are the current contribution rates and investment choices for the company's pension plan?
          </p>
          <div className="scroll-rise max-w-[92%] rounded-2xl rounded-bl-md border border-dashed border-ash/30 px-4 py-3">
            <p className="mb-1 flex items-center gap-1.5 text-sm font-medium text-glow">
              <Ban className="size-4" aria-hidden /> Refused
            </p>
            <p className="leading-relaxed text-ash/85">
              Sorry, I can't help with that. I can only answer questions that NorthwindBot's documents cover, and they don't
              cover this.
            </p>
          </div>
        </div>
      </div>
    </section>
  )
}

function HowItWorks() {
  return (
    <section id="how" aria-labelledby="how-title" className="mx-auto max-w-[88rem] scroll-mt-20 px-5 py-20 sm:px-8 lg:py-28">
      <div className="grid gap-6 lg:grid-cols-[1fr_1.6fr] lg:gap-16">
        <div>
          <h2 id="how-title" className="scroll-rise text-title max-w-[12ch]">
            Seven stages. Each one leaves a file.
          </h2>
          <p className="mt-5 max-w-sm text-muted-foreground">
            Nothing about the agent is hidden. Open any stage's file to see exactly what it decided and why.
          </p>
        </div>
        <ol className="divide-y border-y">
          {STAGES.map((s, i) => (
            <li key={s.name} className="scroll-rise-sm grid grid-cols-[2.5rem_1fr] gap-x-4 gap-y-1 py-5 sm:grid-cols-[2.5rem_10rem_1fr]">
              <span className="pt-0.5 text-sm font-semibold text-link tabular" aria-hidden>
                {i + 1}
              </span>
              <span className="font-semibold">{s.name}</span>
              <span className="col-start-2 text-muted-foreground sm:col-start-3">
                {s.detail} <span className="whitespace-nowrap text-foreground/80">Writes {s.file}.</span>
              </span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

const HONEST: { icon: AppIcon; title: string; body: string }[] = [
  {
    icon: ShieldCheck,
    title: "Topics are checked before anything is built",
    body: "If the documents can't back up a topic in the brief, it becomes a polite refusal instead of a promise.",
  },
  {
    icon: Gavel,
    title: "Rules grade first",
    body: "Facts present, refusals correct, numbers right: rules decide what they can. A second, different model only rules on the grey zone.",
  },
  {
    icon: RotateCcw,
    title: "Fixes that don't help are reverted",
    body: "The optimizer changes one thing at a time. If the score doesn't rise, the change is undone and the attempt is recorded.",
  },
  {
    icon: FlaskConical,
    title: "Some questions are held back",
    body: "The optimizer never sees the hold-out set, so the final score shows whether its fixes generalise.",
  },
  {
    icon: ScrollText,
    title: "Scores round down",
    body: "Only a perfect run reads 100%. Every failing question is listed with the answer, its sources and the judge's reason.",
  },
]

function Honest() {
  return (
    <section aria-labelledby="honest-title" className="border-y bg-surface-2/60">
      <div className="mx-auto grid max-w-[88rem] gap-10 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.6fr] lg:gap-16 lg:py-28">
        <h2 id="honest-title" className="scroll-rise text-title max-w-[12ch]">
          What keeps the score honest
        </h2>
        <dl className="grid gap-x-10 gap-y-9 sm:grid-cols-2">
          {HONEST.map((h) => (
            <div key={h.title} className="scroll-rise-sm">
              <dt className="flex items-start gap-3 font-semibold">
                <h.icon weight="duotone" className="mt-0.5 size-6 shrink-0 text-kiln dark:text-glow" aria-hidden />
                {h.title}
              </dt>
              <dd className="mt-2 pl-9 text-muted-foreground">{h.body}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}

/** Pass/fail as one segment per test question, so the size of the test set is visible too. */
function CaseBar({ passed, total }: { passed: number; total: number }) {
  return (
    <div className="scroll-fill flex h-2.5 gap-[3px]" aria-hidden>
      {Array.from({ length: total }, (_, i) => (
        <span key={i} className={cn("flex-1 rounded-full", i < passed ? "bg-pass" : "bg-fail/70")} />
      ))}
    </div>
  )
}

function ResultCard({ run }: { run: RunSummary }) {
  const scored = run.passed != null && !!run.total
  return (
    <RunLink run={run} className="scroll-rise group flex flex-col rounded-3xl border bg-card p-7 transition-colors hover:border-ember/60 sm:p-8">
      <div className="flex items-baseline justify-between gap-4">
        <h3 className="text-xl font-semibold tracking-[-0.02em] group-hover:text-link">{run.name}</h3>
        {scored && <span className="text-sm text-muted-foreground tabular">{pct(run.passed, run.total)}</span>}
      </div>
      <p className="mt-2 line-clamp-2 text-muted-foreground">{run.brief}</p>
      {scored && (
        <div className="mt-7">
          <p className="mb-3 flex items-baseline gap-2">
            <span className="text-4xl font-semibold tracking-[-0.03em] tabular">
              {run.passed}/{run.total}
            </span>
            <span className="text-muted-foreground">test questions passed</span>
          </p>
          <CaseBar passed={run.passed!} total={run.total!} />
        </div>
      )}
      <div className="mt-7 flex flex-wrap items-center justify-between gap-3 border-t pt-5">
        <ToolPills tools={run.tools} />
        <span className="text-sm font-medium text-link">Open the report</span>
      </div>
    </RunLink>
  )
}

function Results({ runs, loading, failed }: { runs: RunSummary[]; loading: boolean; failed: boolean }) {
  return (
    <section id="results" aria-labelledby="results-title" className="mx-auto max-w-[88rem] scroll-mt-20 px-5 py-20 sm:px-8 lg:py-28">
      <h2 id="results-title" className="scroll-rise text-title max-w-[16ch]">
        Two agents, built from scratch
      </h2>
      <p className="mt-5 max-w-xl text-muted-foreground">
        An HR helpdesk and a ship-parts procurement assistant. Each report shows every question, every fix it tried and what
        still fails.
      </p>
      <div className="mt-12 grid gap-5 md:grid-cols-2">
        {loading && [0, 1].map((i) => <div key={i} className="h-72 animate-pulse rounded-3xl border bg-muted/60" />)}
        {failed && <p className="text-muted-foreground">The showcase runs couldn't be loaded. Is the ForgeAI server running?</p>}
        {!loading && !failed && runs.length === 0 && <p className="text-muted-foreground">No showcase runs on this server yet.</p>}
        {runs.map((run) => (
          <ResultCard key={run.id} run={run} />
        ))}
      </div>
    </section>
  )
}

function Cta() {
  return (
    <section className="scroll-open bg-ember text-char">
      <div className="mx-auto flex max-w-[88rem] flex-col items-start justify-between gap-8 px-5 py-16 sm:px-8 md:flex-row md:items-center lg:py-20">
        <div>
          <h2 className="text-title max-w-[18ch]">Bring a brief and a folder of documents.</h2>
          <p className="mt-4 max-w-md text-[17px] text-char/80">You approve the requirements before anything is generated.</p>
        </div>
        <Button asChild size="lg" className="h-12 shrink-0 rounded-full bg-char px-7 text-base text-ash hover:bg-rust">
          <Link to="/new" onPointerEnter={warmNew}>
            Build an agent
          </Link>
        </Button>
      </div>
    </section>
  )
}

export function Landing() {
  const { data, isLoading, isError } = useRuns()
  const showcase = data?.filter((r) => r.showcase) ?? []
  return (
    <div className="min-h-dvh">
      <Backdrop />
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-card focus:px-3 focus:py-2">
        Skip to content
      </a>
      <Header />
      <main id="main">
        <Hero run={showcase[0]} />
        <Refusals />
        <HowItWorks />
        <Honest />
        <Results runs={showcase} loading={isLoading} failed={isError} />
        <Cta />
      </main>
      <footer className="mx-auto flex max-w-[88rem] flex-wrap items-center justify-between gap-4 px-5 py-10 text-sm text-muted-foreground sm:px-8">
        <Logo />
        <nav aria-label="Footer" className="flex gap-5">
          <Link to="/app" className="hover:text-foreground">Agents</Link>
          <Link to="/new" className="hover:text-foreground">New build</Link>
          <Link to="/chat" className="hover:text-foreground">Chat</Link>
        </nav>
      </footer>
    </div>
  )
}
