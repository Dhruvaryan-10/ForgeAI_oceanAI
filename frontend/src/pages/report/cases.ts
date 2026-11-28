import type { CaseOutcome, EvalCase, RunDetail } from "@/lib/types"

/** The verdict that counts: the final agent's, falling back to the baseline run. */
export function outcomeOf(detail: RunDetail, id: string): CaseOutcome | undefined {
  const r = detail.results[id]
  return r?.final ?? r?.baseline
}

export function expectedText(c: EvalCase): string {
  if (c.must_refuse) return "Refuse"
  if (c.tool_spec?.kind === "days_until") return `Days until ${c.tool_spec.date ?? "?"}`
  if (c.tool_spec?.expected != null) return `${c.tool_spec.expected}${c.tool_spec.worked ? ` (${c.tool_spec.worked})` : ""}`
  return c.expected_facts.join("; ")
}
