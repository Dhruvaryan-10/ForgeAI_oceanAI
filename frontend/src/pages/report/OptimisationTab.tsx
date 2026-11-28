import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from "recharts"
import { m } from "framer-motion"
import { Pill } from "@/components/badges"
import { EASE, WhenVisible } from "@/components/motion"
import { UnifiedDiff } from "@/components/DiffView"
import { CATEGORY_LABEL, FAILURE_LABEL, pctScore } from "@/lib/format"
import type { RunDetail } from "@/lib/types"
import { useChartColors } from "@/lib/useChartColors"
import { cn } from "@/lib/utils"
import { Section } from "./shared"

export function OptimisationTab({ detail }: { detail: RunDetail }) {
  const col = useChartColors()
  const tooltipStyle = { background: col.popover, border: `1px solid ${col.border}`, borderRadius: 12, color: col["popover-foreground"] }
  const axis = { stroke: col["muted-foreground"], fontSize: 12, tickLine: false, axisLine: false }
  const opt = detail.optimization
  const report = detail.report
  const base = report?.scores.baseline_train
  if (!opt || !base) return <p className="text-muted-foreground">The optimizer didn't run in this build.</p>

  type Point = { step: string; best: number; candidate: number | null; kept: boolean }
  const series: Point[] = [{ step: "Baseline", best: base.passed / base.total, candidate: null, kept: true }]
  for (const a of opt.attempts) {
    const previous = series[series.length - 1]?.best ?? 0
    series.push({ step: `Iter ${a.iteration}`, best: a.kept ? a.score_after : previous, candidate: a.score_after, kept: a.kept })
  }
  const best = series[series.length - 1]?.best ?? 0
  const finalTrain = report?.scores.final_train
  const bars = Object.keys(base.per_category).map((c) => ({
    category: CATEGORY_LABEL[c] ?? c,
    baseline: base.per_category[c]?.score ?? 0,
    final: finalTrain?.per_category[c]?.score ?? 0,
  }))
  const kept = opt.attempts.filter((a) => a.kept).length

  return (
    <div className="space-y-10">
      <Section
        title="Score per iteration"
        description={`${opt.attempts.length} fix${opt.attempts.length === 1 ? "" : "es"} tried, ${kept} kept. The line is the best agent so far; dots are each candidate (green kept, amber reverted).`}
      >
        {opt.attempts.length === 0 ? (
          <p className="rounded-2xl border bg-card p-5 text-sm text-muted-foreground">
            Nothing to plot: no fix was attempted. {opt.stop_reason ? `The optimizer stopped because ${opt.stop_reason}.` : ""}
          </p>
        ) : (
        <figure className="rounded-2xl border bg-card h-72 p-4">
          <figcaption className="sr-only">{`Train pass rate from ${pctScore(series[0]?.best)} to ${pctScore(best)}`}</figcaption>
          <WhenVisible className="size-full">
          <ResponsiveContainer>
            <ComposedChart data={series} margin={{ top: 8, right: 16, bottom: 0, left: -12 }}>
              <CartesianGrid stroke={col.border} vertical={false} />
              <XAxis dataKey="step" {...axis} />
              <YAxis domain={[0, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} {...axis} />
              <Tooltip contentStyle={tooltipStyle} formatter={(v) => (typeof v === "number" ? pctScore(v) : String(v))} />
              <Line type="stepAfter" dataKey="best" name="Best so far" stroke={col["chart-1"]} strokeWidth={2} dot={false} animationDuration={900} />
              <Scatter dataKey="candidate" name="Candidate" isAnimationActive={false}>
                {series.map((p, i) => (
                  <Cell key={i} fill={p.kept ? col.pass : col.partial} />
                ))}
              </Scatter>
            </ComposedChart>
          </ResponsiveContainer>
          </WhenVisible>
        </figure>
        )}
      </Section>

      <Section title="By category, train split" description="Baseline against the final agent.">
        <WhenVisible className="rounded-2xl border bg-card h-72 p-4">
          <ResponsiveContainer>
            <BarChart data={bars} margin={{ top: 8, right: 16, bottom: 0, left: -12 }}>
              <CartesianGrid stroke={col.border} vertical={false} />
              <XAxis dataKey="category" {...axis} />
              <YAxis domain={[0, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} {...axis} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: col.accent }} formatter={(v) => (typeof v === "number" ? pctScore(v) : String(v))} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="baseline" name="Baseline" fill={col["chart-5"]} radius={[6, 6, 0, 0]} animationDuration={800} />
              <Bar dataKey="final" name="Final" fill={col["chart-1"]} radius={[6, 6, 0, 0]} animationDuration={800} />
            </BarChart>
          </ResponsiveContainer>
        </WhenVisible>
      </Section>

      <Section title="Every fix attempted" description={`Stopped because: ${opt.stop_reason || "not recorded"}.`}>
        {opt.attempts.length === 0 ? (
          <p className="text-sm text-muted-foreground">No fix was attempted.</p>
        ) : (
          <ol className="space-y-4">
            {opt.attempts.map((a, n) => (
              <m.li
                key={a.iteration}
                initial={{ opacity: 0, y: 14 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, margin: "0px 0px -8% 0px" }}
                transition={{ duration: 0.5, ease: EASE, delay: Math.min(n, 4) * 0.07 }}
                className={cn(
                  "rounded-2xl border border-l-4 p-5",
                  a.kept ? "rounded-2xl border bg-card border-l-pass" : "border-dashed border-l-partial bg-card/50",
                )}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold">Iteration {a.iteration}</span>
                  <Pill tone={a.kept ? "pass" : "partial"}>{a.kept ? "Kept" : "Reverted"}</Pill>
                  <Pill>{FAILURE_LABEL[a.target] ?? a.target}</Pill>
                  <span className="text-xs text-muted-foreground">
                    v{a.from_version} to candidate v{a.candidate_version}, by {a.method}
                  </span>
                </div>
                <p className="mt-3 font-medium">{a.description}</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  Train {pctScore(a.score_before)} to {pctScore(a.score_after)}. {a.reason}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">Aimed at: {a.failing_examples.join(", ")}</p>
                <div className="mt-4 space-y-3">
                  {a.changes.map((ch, i) =>
                    ch.diff ? (
                      <div key={i}>
                        <p className="mb-1 text-xs text-muted-foreground">{ch.field}</p>
                        <UnifiedDiff diff={ch.diff} />
                      </div>
                    ) : (
                      <div key={i} className="grid gap-2 text-xs sm:grid-cols-2">
                        <pre className="overflow-auto rounded-xl border bg-fail/5 p-3 font-mono">{ch.field} before: {JSON.stringify(ch.before, null, 2)}</pre>
                        <pre className="overflow-auto rounded-xl border bg-pass/5 p-3 font-mono">{ch.field} after: {JSON.stringify(ch.after, null, 2)}</pre>
                      </div>
                    ),
                  )}
                </div>
              </m.li>
            ))}
          </ol>
        )}
        {opt.skipped.length > 0 && <p className="text-sm text-muted-foreground">Not applicable, so skipped: {opt.skipped.join("; ")}</p>}
      </Section>
    </div>
  )
}
