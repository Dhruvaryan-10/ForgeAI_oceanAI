import { AlertTriangle } from "@/components/icons"
import { ScoreRing } from "@/components/ScoreRing"
import { compact, duration, pct } from "@/lib/format"
import type { RunDetail, RunScore } from "@/lib/types"
import { Section, Stat } from "./shared"

const frac = (s: RunScore | null | undefined) => (s ? `${s.passed}/${s.total}` : "-")

function Movement({ label, before, after }: { label: string; before: RunScore | null; after: RunScore | null }) {
  return (
    <div className="rounded-2xl border bg-card p-5">
      <p className="text-sm text-muted-foreground">{label}</p>
      <div className="mt-2 flex items-baseline gap-3">
        <span className="text-2xl font-semibold tracking-tight tabular">{pct(after?.passed, after?.total)}</span>
        <span className="text-sm text-muted-foreground tabular">
          {frac(after)} final, {frac(before)} at baseline
        </span>
      </div>
    </div>
  )
}

export function OverviewTab({ detail }: { detail: RunDetail }) {
  const report = detail.report
  const log = detail.build_log
  if (!report) {
    return <p className="text-muted-foreground">This run hasn't produced a report yet.</p>
  }
  const failing = report.final_total - report.final_passed
  const tokens = (log.gen_tokens ?? 0) + (log.judge_tokens ?? 0)
  const calls = (log.gen_calls ?? 0) + (log.judge_calls ?? 0)

  return (
    <div className="space-y-10">
      <div className="flex flex-col gap-6 rounded-2xl border bg-card p-6 sm:flex-row sm:items-center sm:p-8">
        <ScoreRing passed={report.final_passed} total={report.final_total} size={132} stroke={10} label="passed" />
        <div className="min-w-0">
          <p className="text-2xl font-semibold tracking-tight text-balance">
            {report.final_total === 0
              ? "No evaluation was completed."
              : failing === 0
                ? `All ${report.final_total} cases passed.`
                : `${failing} of ${report.final_total} cases still fail.`}
          </p>
          <p className="mt-2 max-w-prose text-muted-foreground">
            {failing === 0 && report.final_total > 0
              ? "With a small eval set this doesn't prove the agent is free of errors. See the limitations."
              : "Scores combine the training cases the optimizer saw and the hold-out cases it didn't. Every failure is listed under Failures."}
          </p>
          {report.stopped && (
            <p className="mt-3 flex items-start gap-2 text-sm text-partial">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden /> The run stopped early: {report.stopped}
            </p>
          )}
        </div>
      </div>

      <Section title="Train and hold-out" description="The optimizer tunes against the train split only, so the hold-out shows whether its changes generalise.">
        <div className="grid gap-4 md:grid-cols-2">
          <Movement label="Train" before={report.scores.baseline_train} after={report.scores.final_train} />
          <Movement label="Hold-out" before={report.scores.baseline_holdout} after={report.scores.final_holdout} />
        </div>
      </Section>

      <Section title="Cost">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Eval cases" value={report.eval_cases} sub={`${report.rejected_cases} generated cases rejected`} />
          <Stat label="Model calls" value={calls || "-"} sub={`${log.gen_calls ?? 0} agent, ${log.judge_calls ?? 0} judge`} />
          <Stat label="Tokens" value={compact(tokens || null)} sub="approximate" />
          <Stat label="Wall time" value={duration(log.wall_seconds)} sub={log.budget ?? undefined} />
        </div>
      </Section>
    </div>
  )
}
