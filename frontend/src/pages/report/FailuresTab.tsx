import { Pill } from "@/components/badges"
import { FAILURE_LABEL, pct } from "@/lib/format"
import type { CaseOutcome, EvalCase, RunDetail } from "@/lib/types"
import { expectedText, outcomeOf } from "./cases"
import { Section } from "./shared"

const ORDER = ["retrieval_miss", "hallucination", "wrong_refusal", "missed_refusal", "incomplete", "tool_error", "format_error"]
const EXPLAIN: Record<string, string> = {
  retrieval_miss: "The passage with the answer was never retrieved, so the agent couldn't use it.",
  hallucination: "The answer claims something that isn't in the retrieved context.",
  wrong_refusal: "The agent declined a question its documents answer.",
  missed_refusal: "The agent answered something it should have declined.",
  incomplete: "Nothing invented, but expected facts are missing.",
  tool_error: "Wrong or missing tool use, so the computed value is wrong.",
  format_error: "The reply broke the output contract and fell back to a safe answer.",
}

export function FailuresTab({ detail }: { detail: RunDetail }) {
  const cases = detail.evals?.cases ?? []
  const groups = new Map<string, { c: EvalCase; o: CaseOutcome }[]>()
  for (const c of cases) {
    const o = outcomeOf(detail, c.id)
    if (o && !o.passed) {
      const key = o.failure_type ?? "format_error"
      groups.set(key, [...(groups.get(key) ?? []), { c, o }])
    }
  }
  const cal = detail.calibration
  const n = cases.length
  const model = detail.build_log.gen_model ?? "the agent model"

  return (
    <div className="space-y-10">
      <Section title="Remaining failures" description="Grouped by what went wrong, with up to five examples each.">
        {groups.size === 0 ? (
          <p className="rounded-2xl border bg-card p-5 text-sm text-muted-foreground">
            {n ? "No failures in the final evaluation. With a small eval set, that doesn't prove there are none." : "No evaluation results yet."}
          </p>
        ) : (
          <div className="space-y-6">
            {ORDER.filter((t) => groups.has(t)).map((t) => {
              const items = groups.get(t) ?? []
              return (
                <div key={t} className="rounded-2xl border bg-card">
                  <div className="flex flex-wrap items-baseline gap-3 border-b px-5 py-4">
                    <h3 className="font-semibold">{FAILURE_LABEL[t]}</h3>
                    <Pill tone="fail">{items.length}</Pill>
                    <p className="w-full text-sm text-muted-foreground sm:w-auto">{EXPLAIN[t]}</p>
                  </div>
                  <ul className="divide-y">
                    {items.slice(0, 5).map(({ c, o }) => (
                      <li key={c.id} className="grid gap-3 px-5 py-4 text-sm md:grid-cols-3">
                        <div>
                          <p className="text-xs text-muted-foreground">{c.id}, {o.split}</p>
                          <p className="mt-1 font-medium">{c.question}</p>
                        </div>
                        <div>
                          <p className="text-xs text-muted-foreground">Expected</p>
                          <p className="mt-1">{expectedText(c)}</p>
                          <p className="mt-2 text-xs text-muted-foreground">Got</p>
                          <p className="mt-1 line-clamp-4">{o.refused ? `Refused: ${o.answer}` : o.answer}</p>
                        </div>
                        <div>
                          <p className="text-xs text-muted-foreground">Why</p>
                          <ul className="mt-1 list-disc space-y-1 pl-4 text-muted-foreground">
                            {o.reasons.slice(0, 3).map((r, i) => (
                              <li key={i}>{r}</li>
                            ))}
                          </ul>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )
            })}
          </div>
        )}
      </Section>

      <Section title="Judge calibration" description="How often the judge agrees with ten hand-labelled answers, before any of this run's verdicts are trusted.">
        {cal ? (
          <div className="space-y-4">
            <p className="text-2xl font-semibold tabular">
              {cal.agreed}/{cal.n} <span className="text-base font-normal text-muted-foreground">agree ({pct(cal.agreed, cal.n)}), {cal.llm_used} needed the LLM judge</span>
            </p>
            {cal.disagreements.length > 0 && (
              <ul className="divide-y rounded-2xl border bg-card text-sm">
                {cal.disagreements.map((d) => (
                  <li key={d.id} className="flex flex-col gap-1 px-5 py-3 sm:flex-row sm:gap-4">
                    <span className="w-16 shrink-0 font-medium">{d.id}</span>
                    <span className="w-48 shrink-0 text-muted-foreground">label {d.label}, judged {d.judged}</span>
                    <span className="text-muted-foreground">{d.note}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Calibration didn't run.</p>
        )}
      </Section>

      <Section title="Known limitations">
        <ul className="list-disc space-y-2 pl-5 text-sm text-muted-foreground">
          <li>The agent runs on {model}, a small model. Answers vary between runs, so a re-run can move scores by several points.</li>
          {n > 0 && <li>{n} eval cases: one case is worth about {Math.round(100 / n)} points, and the hold-out is roughly a third of that set.</li>}
          <li>Eval cases are written by a model. They are validated against the documents, but they still reflect what it thought to ask.</li>
          <li>Fact matching is word and number overlap. It can pass an answer that uses the right words but contradicts them, and it can miss paraphrases.</li>
          <li>The LLM judge only grades the grey zone and is a different model from the agent, but it is still an LLM with its own errors.</li>
          <li>The optimizer applies one fix at a time from a fixed list. It can't invent new kinds of fixes.</li>
        </ul>
      </Section>
    </div>
  )
}
