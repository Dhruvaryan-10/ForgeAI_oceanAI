import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, PauseCircle, Sparkles, XCircle } from "@/components/icons"
import type { ReactNode } from "react"
import { FAILURE_LABEL, toolLabel } from "@/lib/format"
import { cn } from "@/lib/utils"

type Tone = "pass" | "partial" | "fail" | "accent" | "muted"

const TONES: Record<Tone, string> = {
  pass: "border-pass/30 bg-pass/10 text-pass",
  partial: "border-partial/30 bg-partial/10 text-partial",
  fail: "border-fail/30 bg-fail/10 text-fail",
  accent: "border-primary/40 bg-primary/12 text-link",
  muted: "border-border bg-muted text-muted-foreground",
}

export function Pill({ tone = "muted", icon, children, className }: { tone?: Tone; icon?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 text-xs font-medium [&>svg]:size-3.5",
        TONES[tone],
        className,
      )}
    >
      {icon}
      {children}
    </span>
  )
}

const RUN_STATUS: Record<string, { tone: Tone; label: string; icon: ReactNode }> = {
  done: { tone: "pass", label: "Complete", icon: <CheckCircle2 /> },
  failed: { tone: "fail", label: "Failed", icon: <XCircle /> },
  stopped: { tone: "partial", label: "Stopped by budget", icon: <PauseCircle /> },
  expired: { tone: "muted", label: "Expired", icon: <CircleDashed /> },
  incomplete: { tone: "muted", label: "Incomplete", icon: <CircleDashed /> },
  queued: { tone: "muted", label: "Queued", icon: <Loader2 className="animate-spin" /> },
  running: { tone: "accent", label: "Building", icon: <Loader2 className="animate-spin" /> },
  intake: { tone: "accent", label: "Reading documents", icon: <Loader2 className="animate-spin" /> },
  drafting: { tone: "accent", label: "Drafting requirements", icon: <Loader2 className="animate-spin" /> },
  awaiting_answers: { tone: "partial", label: "Needs your answers", icon: <AlertTriangle /> },
  awaiting_approval: { tone: "partial", label: "Needs your approval", icon: <AlertTriangle /> },
}

export function StatusPill({ status }: { status: string }) {
  const s = RUN_STATUS[status] ?? { tone: "muted" as Tone, label: status, icon: <CircleDashed /> }
  return (
    <Pill tone={s.tone} icon={s.icon}>
      {s.label}
    </Pill>
  )
}

export function VerdictPill({ verdict }: { verdict: string }) {
  const tone: Tone = verdict === "supported" ? "pass" : verdict === "partial" ? "partial" : "fail"
  return <Pill tone={tone}>{verdict.charAt(0).toUpperCase() + verdict.slice(1)}</Pill>
}

export function OutcomePill({ passed, failure }: { passed: boolean | undefined; failure?: string | null }) {
  if (passed === undefined) return <Pill>Not run</Pill>
  return passed ? (
    <Pill tone="pass" icon={<CheckCircle2 />}>
      Pass
    </Pill>
  ) : (
    <Pill tone="fail" icon={<XCircle />}>
      {failure ? FAILURE_LABEL[failure] ?? failure : "Fail"}
    </Pill>
  )
}

export function ShowcasePill() {
  return (
    <Pill tone="accent" icon={<Sparkles />}>
      Showcase
    </Pill>
  )
}

export function ToolPills({ tools, className }: { tools: string[]; className?: string }) {
  if (!tools.length) return <Pill className={className}>Documents only: no tools</Pill>
  return (
    <span className={cn("flex flex-wrap gap-1.5", className)}>
      {tools.map((t) => (
        <Pill key={t}>{toolLabel(t)}</Pill>
      ))}
    </span>
  )
}
