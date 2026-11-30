// Shapes returned by the FastAPI backend (server/). Optional where a half-finished run may lack data.

export type Verdict = "supported" | "partial" | "unsupported"
export type FailureType =
  | "retrieval_miss"
  | "hallucination"
  | "wrong_refusal"
  | "missed_refusal"
  | "incomplete"
  | "tool_error"
  | "format_error"
export type Category = "answerable" | "multi_fact" | "refusal" | "out_of_scope" | "tool" | "adversarial"
export const CATEGORIES: Category[] = ["answerable", "multi_fact", "refusal", "out_of_scope", "tool", "adversarial"]

export interface Health {
  status: string
  backend: string
  gen_model: string
  judge_model: string
  api_key_set: boolean
  llm_reachable: boolean
  reason: string
  queue_waiting: number
  running: boolean
  limits: { max_upload_mb: number; max_files: number; default_max_llm_calls: number; default_max_iters: number }
}

export interface RunSummary {
  id: string
  name: string
  brief: string
  status: string
  passed: number | null
  total: number | null
  score: number | null
  tools: string[]
  created: string
  showcase: boolean
  has_agent: boolean
}

export interface TopicSupport {
  topic: string
  score: number
  verdict: Verdict
  evidence: string[]
  note: string
}

export interface Requirements {
  brief: string
  agent_name: string
  scope: string
  audience: string
  tone: string
  must_answer_topics: string[]
  must_refuse_topics: string[]
  clarifications: { question: string; answer: string }[]
  needs_capabilities: string[]
  groundability: { topics: TopicSupport[]; blocking: boolean; summary: string } | null
  approved: boolean
}

export interface ToolRef {
  name: string
  reason: string
}

export interface AgentDef {
  name: string
  version: number
  created_at: string
  system_prompt: string
  docs: { chunk_size: number; overlap: number; heading_split: boolean }
  retrieval: { method: string; top_k: number; min_score: number }
  tools: ToolRef[]
  tool_planning?: boolean
  must_answer_topics: string[]
  must_refuse_topics: string[]
  refusal_message: string
  generation_log: { field: string; method: string; note: string }[]
}

export interface AgentVersion {
  version: number
  file: string
  system_prompt: string
  retrieval: AgentDef["retrieval"]
  docs: AgentDef["docs"]
  tools: ToolRef[]
  tool_planning?: boolean
}

export interface EvalCase {
  id: string
  category: Category
  question: string
  expected_facts: string[]
  source_doc: string | null
  source_quote: string | null
  must_refuse: boolean
  needs_tool: string | null
  tool_spec: { kind: string; expected?: number; date?: string; worked?: string } | null
  difficulty: string
  provenance: Record<string, unknown>
}

export interface EvalSet {
  agent_name: string
  seed: number
  quotas: Record<string, number>
  cases: EvalCase[]
  rejected: { category: string; question: string; reason: string }[]
  notes: string[]
}

export interface Source {
  doc: string
  quote: string
}

export interface ToolCall {
  name: string
  args: Record<string, unknown>
  result: string
}

export interface CaseOutcome {
  split: string
  agent_version: number
  passed: boolean
  failure_type: FailureType | null
  reasons: string[]
  judged_by: "rule" | "llm"
  checks: Record<string, unknown>
  answer: string
  refused: boolean
  confidence: string
  sources: Source[]
  tool_calls: ToolCall[]
  retrieved: string[]
  warnings: string[]
}

export interface RunScore {
  passed: number
  total: number
  per_category: Record<string, { passed: number; total: number; score: number }>
}

export interface ReportJson {
  agent: string
  final_version: number | null
  tools: string[] | null
  scores: Record<"baseline_train" | "baseline_holdout" | "final_train" | "final_holdout", RunScore | null>
  final_passed: number
  final_total: number
  remaining_failures: number
  eval_cases: number
  rejected_cases: number
  judge_agreement: number | null
  attempts: { iteration: number; target: string; fix: string; kept: boolean; score_before: number; score_after: number }[]
  stopped: string | null
}

export interface Attempt {
  iteration: number
  target: FailureType
  fix: string
  description: string
  method: string
  from_version: number
  candidate_version: number
  changes: { field: string; before: unknown; after: unknown; diff: string }[]
  score_before: number
  score_after: number
  per_category_before: Record<string, number>
  per_category_after: Record<string, number>
  kept: boolean
  reason: string
  failing_examples: string[]
}

export interface Optimization {
  baseline_version: number
  final_version: number
  attempts: Attempt[]
  skipped: string[]
  stop_reason: string
}

export interface Calibration {
  n: number
  agreed: number
  agreement: number
  llm_used: number
  disagreements: { id: string; label: string; judged: string; note: string }[]
}

export interface BuildLog {
  gen_model?: string
  judge_model?: string
  stages?: { name: string; status: string; seconds: number; llm_calls: number }[]
  stopped?: string | null
  gen_calls?: number
  gen_tokens?: number
  judge_calls?: number
  judge_tokens?: number
  wall_seconds?: number
  budget?: string | null
}

export interface RunDetail {
  summary: RunSummary | null
  report: ReportJson | null
  requirements: Requirements | null
  groundability: Requirements["groundability"]
  agent: AgentDef | null
  versions: AgentVersion[]
  evals: EvalSet | null
  results: Record<string, { baseline?: CaseOutcome; final?: CaseOutcome }>
  optimization: Optimization | null
  calibration: Calibration | null
  build_log: BuildLog
  files: string[]
}

export type StageStatus = { status: string; started?: number; seconds?: number | null; llm_calls?: number | null }

export interface BuildSnapshot {
  id: string
  status: string
  auto: boolean
  brief: string
  max_iters: number
  max_llm_calls: number | null
  created: number
  elapsed: number
  llm_calls: number
  error: string | null
  exit_code: number | null
  stages: Record<string, StageStatus>
  questions: { question: string; why: string }[]
  requirements: Requirements | null
  intake_warnings: string[]
  has_run: boolean
}

export interface BuildEvent {
  id?: number
  type: string
  ts?: number
  [key: string]: unknown
}

export interface ChatReply {
  answer: string
  sources: Source[]
  refused: boolean
  confidence: "high" | "medium" | "low"
  retrieved: string[]
  tool_calls: ToolCall[]
  warnings: string[]
  llm_calls: number
  agent: string
  version: number
}
