import { useQuery } from "@tanstack/react-query"
import type { BuildSnapshot, ChatReply, Health, Requirements, RunDetail, RunSummary } from "./types"

/** An API failure with the server's own explanation (FastAPI's `detail`). */
export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new ApiError(0, "Can't reach the ForgeAI server. Check that it is running.")
  }
  if (!response.ok) {
    let message = `Request failed (HTTP ${response.status}).`
    try {
      const body = (await response.json()) as { detail?: unknown }
      if (typeof body.detail === "string") message = body.detail
      else if (Array.isArray(body.detail)) message = "Some fields are invalid. Check the form and try again."
    } catch {
      /* non-JSON error body: keep the generic message */
    }
    throw new ApiError(response.status, message)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

const json = (body: unknown): RequestInit => ({
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
})

export const api = {
  health: () => request<Health>("/api/health"),
  runs: () => request<RunSummary[]>("/api/runs"),
  run: (id: string) => request<RunDetail>(`/api/runs/${encodeURIComponent(id)}`),
  build: (id: string) => request<BuildSnapshot>(`/api/builds/${encodeURIComponent(id)}`),
  createBuild: (form: FormData) =>
    request<{ run_id: string; status: string; queue_position: number }>("/api/builds", { method: "POST", body: form }),
  answer: (id: string, answers: string[]) =>
    request<{ status: string }>(`/api/builds/${encodeURIComponent(id)}/answers`, { method: "POST", ...json({ answers }) }),
  editRequirements: (id: string, must_answer_topics: string[], must_refuse_topics: string[]) =>
    request<{ requirements: Requirements }>(`/api/builds/${encodeURIComponent(id)}/requirements`, {
      method: "PUT",
      ...json({ must_answer_topics, must_refuse_topics }),
    }),
  stop: (id: string) => request<{ status: string }>(`/api/builds/${encodeURIComponent(id)}/stop`, { method: "POST" }),
  deleteRun: (id: string) => request<void>(`/api/runs/${encodeURIComponent(id)}`, { method: "DELETE" }),
  approve: (id: string) => request<{ status: string }>(`/api/builds/${encodeURIComponent(id)}/approve`, { method: "POST" }),
  chat: (id: string, message: string, history: { role: "user" | "assistant"; content: string }[]) =>
    request<ChatReply>(`/api/runs/${encodeURIComponent(id)}/chat`, { method: "POST", ...json({ message, history }) }),
  fileUrl: (id: string, name: string) => `/api/runs/${encodeURIComponent(id)}/files/${encodeURIComponent(name)}`,
}

export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000 })
export const useRuns = () => useQuery({ queryKey: ["runs"], queryFn: api.runs, refetchInterval: 15_000 })
export const useRun = (id: string) => useQuery({ queryKey: ["run", id], queryFn: () => api.run(id), enabled: !!id })
