import { m } from "framer-motion"
import type { ReactNode } from "react"
import { Download, FileJson, FileText, MessagesSquare } from "@/components/icons"
import { Link, useParams, useSearchParams } from "react-router-dom"
import { ShowcasePill, StatusPill, ToolPills } from "@/components/badges"
import { EASE } from "@/components/motion"
import { runTransitionName } from "@/components/RunCard"
import { ErrorState, PageSkeleton } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api, useRun } from "@/lib/api"
import { shortDate } from "@/lib/format"
import type { RunDetail } from "@/lib/types"
import { AgentTab } from "./report/AgentTab"
import { EvaluationTab } from "./report/EvaluationTab"
import { FailuresTab } from "./report/FailuresTab"
import { OptimisationTab } from "./report/OptimisationTab"
import { OverviewTab } from "./report/OverviewTab"
import { RequirementsTab } from "./report/RequirementsTab"
import { Section } from "./report/shared"

const TABS = [
  { key: "overview", label: "Overview" },
  { key: "requirements", label: "Requirements" },
  { key: "agent", label: "Agent" },
  { key: "evaluation", label: "Evaluation" },
  { key: "optimisation", label: "Optimisation" },
  { key: "failures", label: "Failures" },
  { key: "downloads", label: "Downloads" },
] as const

const FILE_INFO: Record<string, { label: string; detail: string; icon: typeof FileText }> = {
  "report.md": { label: "report.md", detail: "The full written report", icon: FileText },
  "agent.yaml": { label: "agent.yaml", detail: "The final agent definition", icon: FileText },
  "evals.json": { label: "evals.json", detail: "Every eval case, plus the rejected ones", icon: FileJson },
  "report.json": { label: "report.json", detail: "Machine-readable summary", icon: FileJson },
  "requirements.json": { label: "requirements.json", detail: "Requirements and groundability", icon: FileJson },
}

/** Tab panels mount on selection, so this fades each one in as it opens. */
function Fade({ children }: { children: ReactNode }) {
  return (
    <m.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.32, ease: EASE }}>
      {children}
    </m.div>
  )
}

function DownloadsTab({ id, detail }: { id: string; detail: RunDetail }) {
  return (
    <Section title="Downloads" description="The run's artifacts, exactly as written.">
      <ul className="grid gap-3 sm:grid-cols-2">
        {detail.files.map((name) => {
          const info = FILE_INFO[name]
          const Icon = info?.icon ?? FileText
          return (
            <li key={name}>
              <a
                href={api.fileUrl(id, name)}
                download
                className="rounded-2xl border bg-card flex items-center gap-4 p-5 hover:border-primary/40"
              >
                <Icon className="size-5 text-muted-foreground" aria-hidden />
                <span className="flex-1">
                  <span className="block font-medium">{info?.label ?? name}</span>
                  <span className="block text-sm text-muted-foreground">{info?.detail}</span>
                </span>
                <Download className="size-4 text-muted-foreground" aria-hidden />
              </a>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

export function RunReport() {
  const { id = "" } = useParams()
  const [params, setParams] = useSearchParams()
  const tab = TABS.some((t) => t.key === params.get("tab")) ? (params.get("tab") as string) : "overview"
  const { data: detail, isLoading, error, refetch } = useRun(id)

  if (isLoading) return <PageSkeleton />
  if (error || !detail) {
    return <ErrorState title="This run couldn't be opened" error={error ?? new Error("Not found")} action={<Button variant="outline" size="sm" onClick={() => refetch()}>Try again</Button>} />
  }
  const s = detail.summary

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-start justify-between gap-6" style={{ viewTransitionName: runTransitionName(id, "card") }}>
        <div className="min-w-0 max-w-3xl">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            {s?.showcase && <ShowcasePill />}
            {s && s.status !== "done" && <StatusPill status={s.status} />}
            {s?.created && <span className="text-xs text-muted-foreground">{shortDate(s.created)}</span>}
          </div>
          <h1 className="text-3xl font-semibold tracking-[-0.03em] sm:text-4xl" style={{ viewTransitionName: runTransitionName(id, "title") }}>{s?.name ?? id}</h1>
          {s?.brief && <p className="mt-2 text-muted-foreground text-pretty">{s.brief}</p>}
          <ToolPills tools={s?.tools ?? []} className="mt-3" />
        </div>
        {s?.has_agent && (
          <Button asChild>
            <Link to={`/chat/${id}`}>
              <MessagesSquare /> Chat with this agent
            </Link>
          </Button>
        )}
      </header>

      <Tabs value={tab} onValueChange={(v) => setParams({ tab: v }, { replace: true })}>
        <div className="-mx-4 overflow-x-auto overflow-y-hidden px-4 py-1 [scrollbar-width:none] sm:mx-0 sm:px-0 [&::-webkit-scrollbar]:hidden">
          <TabsList className="w-max">
            {TABS.map((t) => (
              <TabsTrigger
                key={t.key}
                value={t.key}
                className="isolate px-3 data-active:bg-transparent data-active:shadow-none dark:data-active:border-transparent dark:data-active:bg-transparent"
              >
                {tab === t.key && (
                  <m.span
                    layoutId="report-tab"
                    aria-hidden
                    className="absolute inset-0 -z-10 rounded-md border bg-background shadow-sm dark:border-input dark:bg-input/40"
                    transition={{ type: "spring", stiffness: 420, damping: 34 }}
                  />
                )}
                {t.label}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        <TabsContent value="overview" className="pt-6"><Fade><OverviewTab detail={detail} /></Fade></TabsContent>
        <TabsContent value="requirements" className="pt-6"><Fade><RequirementsTab detail={detail} /></Fade></TabsContent>
        <TabsContent value="agent" className="pt-6"><Fade><AgentTab detail={detail} /></Fade></TabsContent>
        <TabsContent value="evaluation" className="pt-6"><Fade><EvaluationTab detail={detail} /></Fade></TabsContent>
        <TabsContent value="optimisation" className="pt-6"><Fade><OptimisationTab detail={detail} /></Fade></TabsContent>
        <TabsContent value="failures" className="pt-6"><Fade><FailuresTab detail={detail} /></Fade></TabsContent>
        <TabsContent value="downloads" className="pt-6"><Fade><DownloadsTab id={id} detail={detail} /></Fade></TabsContent>
      </Tabs>
    </div>
  )
}
