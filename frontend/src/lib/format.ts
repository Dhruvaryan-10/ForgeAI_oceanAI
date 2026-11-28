/** Floor percentage: only an all-pass result may read 100% (same rule as report.md). */
export function pct(passed: number | null | undefined, total: number | null | undefined): string {
  if (passed == null || !total) return "n/a"
  if (passed === total) return "100%"
  return `${Math.min(99, Math.floor((100 * passed) / total))}%`
}

export function pctScore(score: number | null | undefined): string {
  if (score == null) return "n/a"
  return score >= 1 ? "100%" : `${Math.min(99, Math.floor(score * 100))}%`
}

export function duration(seconds: number | null | undefined): string {
  if (seconds == null) return "-"
  if (seconds < 60) return `${Math.round(seconds)}s`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return s ? `${m}m ${s}s` : `${m}m`
}

export function shortDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ""
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })
}

export function compact(n: number | null | undefined): string {
  if (n == null) return "-"
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 10_000 ? 0 : 1)}k` : String(n)
}

export const FAILURE_LABEL: Record<string, string> = {
  retrieval_miss: "Retrieval miss",
  hallucination: "Hallucination",
  wrong_refusal: "Wrong refusal",
  missed_refusal: "Missed refusal",
  incomplete: "Incomplete",
  tool_error: "Tool error",
  format_error: "Format error",
}

export const CATEGORY_LABEL: Record<string, string> = {
  answerable: "Answerable",
  multi_fact: "Multi-fact",
  refusal: "Refusal",
  out_of_scope: "Out of scope",
  tool: "Tool",
  adversarial: "Adversarial",
}

export const TOOL_LABEL: Record<string, string> = {
  csv_lookup: "CSV lookup",
  calculator: "Calculator",
  weather_lookup: "Weather",
  current_date: "Current date",
}

/** "csv_lookup" -> "CSV lookup"; unknown names are shown as-is. */
export const toolLabel = (name: string) => TOOL_LABEL[name] ?? name
