import { Search } from "@/components/icons"
import { useMemo, useState } from "react"
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"
import { OutcomePill, Pill } from "@/components/badges"
import { WhenVisible } from "@/components/motion"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { CATEGORY_LABEL, toolLabel } from "@/lib/format"
import { CATEGORIES, type EvalCase, type RunDetail } from "@/lib/types"
import { useChartColors } from "@/lib/useChartColors"
import { cn } from "@/lib/utils"
import { expectedText, outcomeOf } from "./cases"
import { Section } from "./shared"

function Composition({ cases }: { cases: EvalCase[] }) {
  const col = useChartColors()
  const SLICE = [col["chart-1"], col["chart-2"], col["chart-3"], col["chart-4"], col["chart-5"], col["muted-foreground"]]
  const data = CATEGORIES.map((c) => ({ name: CATEGORY_LABEL[c] ?? c, value: cases.filter((x) => x.category === c).length })).filter((d) => d.value)
  return (
    <div className="rounded-2xl border bg-card flex flex-col items-center gap-6 p-6 sm:flex-row">
      <figure className="size-44 shrink-0">
        <figcaption className="sr-only">{`Eval set: ${data.map((d) => `${d.value} ${d.name}`).join(", ")}`}</figcaption>
        <WhenVisible className="size-full">
        <ResponsiveContainer>
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius={52} outerRadius={80} paddingAngle={2} stroke={col.card} strokeWidth={2} animationDuration={800}>
              {data.map((_, i) => (
                <Cell key={i} fill={SLICE[i % SLICE.length]} />
              ))}
            </Pie>
            <Tooltip contentStyle={{ background: col.popover, border: `1px solid ${col.border}`, borderRadius: 12, color: col["popover-foreground"] }} />
          </PieChart>
        </ResponsiveContainer>
        </WhenVisible>
      </figure>
      <ul className="grid w-full grid-cols-2 gap-x-6 gap-y-2 text-sm">
        {data.map((d, i) => (
          <li key={d.name} className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-full" style={{ background: SLICE[i % SLICE.length] }} />
            <span className="flex-1">{d.name}</span>
            <span className="tabular text-muted-foreground">{d.value}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function CaseDrawer({ detail, c, onClose }: { detail: RunDetail; c: EvalCase | null; onClose: () => void }) {
  const o = c ? outcomeOf(detail, c.id) : undefined
  return (
    <Sheet open={!!c} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        {c && (
          <>
            <SheetHeader>
              <div className="flex flex-wrap items-center gap-2">
                <Pill>{c.id}</Pill>
                <Pill>{CATEGORY_LABEL[c.category] ?? c.category}</Pill>
                <OutcomePill passed={o?.passed} failure={o?.failure_type} />
              </div>
              <SheetTitle className="pt-2 text-left text-lg leading-snug">{c.question}</SheetTitle>
              <SheetDescription className="text-left">
                {o ? `Judged by ${o.judged_by === "llm" ? "the LLM judge" : "deterministic rules"} on the ${o.split} split.` : "This case was not run."}
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-6 px-4 pb-8 text-sm">
              <div>
                <p className="font-medium">Expected</p>
                <p className="mt-1 text-muted-foreground">{expectedText(c)}</p>
                {c.source_quote && <blockquote className="mt-2 border-l-2 border-primary/50 pl-3 text-muted-foreground">{c.source_quote}</blockquote>}
                {c.source_doc && <p className="mt-1 text-xs text-muted-foreground">{c.source_doc}</p>}
              </div>
              {o && (
                <>
                  <div>
                    <p className="font-medium">Agent's answer {o.refused && <Pill tone="partial" className="ml-2">Refused</Pill>}</p>
                    <p className="mt-1 whitespace-pre-wrap">{o.answer || "(empty)"}</p>
                    <p className="mt-1 text-xs text-muted-foreground">Confidence: {o.confidence}</p>
                  </div>
                  {o.sources.length > 0 && (
                    <div>
                      <p className="font-medium">Cited</p>
                      <ul className="mt-2 space-y-2">
                        {o.sources.map((s, i) => (
                          <li key={i} className="rounded-xl border bg-surface-2/50 p-3">
                            <p className="text-xs text-muted-foreground">{s.doc}</p>
                            <p className="mt-1">"{s.quote}"</p>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {o.tool_calls.length > 0 && (
                    <div>
                      <p className="font-medium">Tool calls</p>
                      <ul className="mt-2 space-y-2">
                        {o.tool_calls.map((t, i) => (
                          <li key={i} className="rounded-xl border bg-surface-2/50 p-3 font-mono text-xs">
                            <p className="font-sans text-sm font-medium">{toolLabel(t.name)}</p>
                            <p className="mt-1 text-muted-foreground">{JSON.stringify(t.args)}</p>
                            <pre className="mt-2 whitespace-pre-wrap">{t.result}</pre>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div>
                    <p className="font-medium">Why</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-muted-foreground">
                      {o.reasons.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  </div>
                  {o.warnings.length > 0 && (
                    <div>
                      <p className="font-medium">Runner warnings</p>
                      <ul className="mt-1 list-disc space-y-1 pl-5 text-partial">
                        {o.warnings.map((w, i) => (
                          <li key={i}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </>
              )}
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}

export function EvaluationTab({ detail }: { detail: RunDetail }) {
  const cases = useMemo(() => detail.evals?.cases ?? [], [detail.evals])
  const [query, setQuery] = useState("")
  const [category, setCategory] = useState("all")
  const [outcome, setOutcome] = useState("all")
  const [open, setOpen] = useState<EvalCase | null>(null)

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase()
    return cases.filter((c) => {
      const o = outcomeOf(detail, c.id)
      if (category !== "all" && c.category !== category) return false
      if (outcome === "pass" && !o?.passed) return false
      if (outcome === "fail" && (o?.passed ?? true)) return false
      if (q && !`${c.id} ${c.question} ${expectedText(c)} ${o?.answer ?? ""}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [cases, detail, query, category, outcome])

  if (!detail.evals) return <p className="text-muted-foreground">No eval set was generated in this run.</p>

  return (
    <div className="space-y-10">
      <Section title="Composition" description={`${cases.length} cases written from the documents with fixed quotas, seed ${detail.evals.seed}.`}>
        <Composition cases={cases} />
      </Section>

      <Section title="Every case" description="Click a row for the full answer, citations, tool calls and the judge's reasons.">
        <div className="flex flex-wrap gap-3">
          <div className="relative min-w-56 flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search questions and answers" className="pl-9" aria-label="Search cases" />
          </div>
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger className="w-44" aria-label="Category">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All categories</SelectItem>
              {CATEGORIES.map((c) => (
                <SelectItem key={c} value={c}>{CATEGORY_LABEL[c]}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={outcome} onValueChange={setOutcome}>
            <SelectTrigger className="w-36" aria-label="Outcome">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Pass and fail</SelectItem>
              <SelectItem value="pass">Passed</SelectItem>
              <SelectItem value="fail">Failed</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="overflow-x-auto rounded-2xl border">
          <table className="w-full min-w-[760px] text-sm">
            <thead className="bg-surface-2/50 text-left text-muted-foreground">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">Question</th>
                <th scope="col" className="px-4 py-3 font-medium">Expected</th>
                <th scope="col" className="px-4 py-3 font-medium">Got</th>
                <th scope="col" className="px-4 py-3 font-medium">Verdict</th>
                <th scope="col" className="px-4 py-3 font-medium">Judged by</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => {
                const o = outcomeOf(detail, c.id)
                return (
                  <tr
                    key={c.id}
                    tabIndex={0}
                    onClick={() => setOpen(c)}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setOpen(c))}
                    className={cn("cursor-pointer border-t align-top hover:bg-accent/40 focus-visible:bg-accent/40", o && !o.passed && "bg-fail/[0.03]")}
                    aria-label={`Case ${c.id}: ${c.question}`}
                  >
                    <td className="max-w-xs px-4 py-3">
                      <span className="mr-2 text-xs text-muted-foreground tabular">{c.id}</span>
                      <span className="line-clamp-2">{c.question}</span>
                    </td>
                    <td className="max-w-[14rem] px-4 py-3 text-muted-foreground">
                      <span className="line-clamp-2">{expectedText(c)}</span>
                    </td>
                    <td className="max-w-xs px-4 py-3">
                      <span className="line-clamp-2">{o ? (o.refused ? `Refused: ${o.answer}` : o.answer) : "-"}</span>
                    </td>
                    <td className="px-4 py-3">
                      <OutcomePill passed={o?.passed} failure={o?.failure_type} />
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">{o ? (o.judged_by === "llm" ? "LLM" : "Rule") : "-"}</td>
                  </tr>
                )
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-muted-foreground">
                    No cases match these filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Section>

      <Section
        title="Rejected while generating"
        description="Cases the generator wrote but validation threw out: unsupported facts, copied wording, duplicates, or out-of-scope questions the documents actually answer."
      >
        {detail.evals.rejected.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing was rejected.</p>
        ) : (
          <ul className="divide-y rounded-2xl border bg-card">
            {detail.evals.rejected.map((r, i) => (
              <li key={i} className="space-y-1 px-5 py-3 text-sm">
                <p>
                  <span className="mr-2 text-xs text-muted-foreground">{CATEGORY_LABEL[r.category] ?? r.category}</span>
                  {r.question}
                </p>
                <p className="text-xs text-muted-foreground">{r.reason}</p>
              </li>
            ))}
          </ul>
        )}
        {detail.evals.notes.length > 0 && (
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
            {detail.evals.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        )}
      </Section>

      <CaseDrawer detail={detail} c={open} onClose={() => setOpen(null)} />
    </div>
  )
}

