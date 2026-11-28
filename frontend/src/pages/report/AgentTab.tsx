import { useState } from "react"
import { Pill } from "@/components/badges"
import { CodeBlock } from "@/components/CodeBlock"
import { DiffView } from "@/components/DiffView"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { toolLabel } from "@/lib/format"
import type { RunDetail } from "@/lib/types"
import { Section } from "./shared"

const settingsText = (v: RunDetail["versions"][number]) =>
  JSON.stringify({ retrieval: v.retrieval, docs: v.docs, tools: v.tools.map((t) => t.name), tool_planning: !!v.tool_planning }, null, 2)

export function AgentTab({ detail }: { detail: RunDetail }) {
  const agent = detail.agent
  const versions = detail.versions
  const [from, setFrom] = useState(() => String(versions[0]?.version ?? ""))
  const [to, setTo] = useState(() => String(agent?.version ?? versions[versions.length - 1]?.version ?? ""))
  if (!agent) return <p className="text-muted-foreground">No agent was generated in this run.</p>
  const a = versions.find((v) => String(v.version) === from)
  const b = versions.find((v) => String(v.version) === to)

  return (
    <div className="space-y-10">
      <Section title="Tools" description="Each tool is attached only with a reason. Documents-only agents get none.">
        {agent.tools.length === 0 ? (
          <Pill>Documents only: no tools</Pill>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2">
            {agent.tools.map((t) => (
              <li key={t.name} className="rounded-2xl border bg-card p-5">
                <p className="font-medium">{toolLabel(t.name)}</p>
                <p className="mt-1 text-sm text-muted-foreground">{t.reason}</p>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title="Retrieval">
        <dl className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
          {[
            ["Method", agent.retrieval.method.toUpperCase()],
            ["Top k", agent.retrieval.top_k],
            ["Min score", agent.retrieval.min_score],
            ["Chunk size", agent.docs.chunk_size],
            ["Heading split", agent.docs.heading_split ? "On" : "Off"],
            ...(agent.tools.length ? [["Tool planning", agent.tool_planning ? "On" : "Off"]] : []),
          ].map(([k, v]) => (
            <div key={String(k)} className="rounded-2xl border bg-card p-4">
              <dt className="text-sm text-muted-foreground">{k}</dt>
              <dd className="mt-1 text-lg font-semibold tabular">{v}</dd>
            </div>
          ))}
        </dl>
      </Section>

      <Section title={`System prompt (v${agent.version})`}>
        <CodeBlock code={agent.system_prompt} title="system_prompt" />
      </Section>

      {versions.length > 1 && (
        <Section title="Compare versions" description="Every version the optimizer tried is saved, including the ones it reverted.">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <Select value={from} onValueChange={setFrom}>
              <SelectTrigger className="w-32" aria-label="From version">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {versions.map((v) => (
                  <SelectItem key={v.version} value={String(v.version)}>v{v.version}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <span className="text-muted-foreground">to</span>
            <Select value={to} onValueChange={setTo}>
              <SelectTrigger className="w-32" aria-label="To version">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {versions.map((v) => (
                  <SelectItem key={v.version} value={String(v.version)}>
                    v{v.version}
                    {v.version === agent.version ? " (final)" : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {a && b && (
            <div className="space-y-3">
              <DiffView before={settingsText(a)} after={settingsText(b)} />
              <DiffView before={a.system_prompt} after={b.system_prompt} />
            </div>
          )}
        </Section>
      )}

      {agent.generation_log.length > 0 && (
        <Section title="How it was generated" description="Each decision, and whether a rule, the model, or a patch made it.">
          <ul className="divide-y rounded-2xl border bg-card">
            {agent.generation_log.map((e, i) => (
              <li key={i} className="flex flex-col gap-1 px-5 py-3 text-sm sm:flex-row sm:items-baseline sm:gap-4">
                <span className="w-40 shrink-0 font-medium">{e.field}</span>
                <Pill tone={e.method === "patched" ? "partial" : e.method === "llm" ? "accent" : "muted"} className="w-fit">
                  {e.method}
                </Pill>
                <span className="text-muted-foreground">{e.note}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  )
}
