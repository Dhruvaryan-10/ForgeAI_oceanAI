import { VerdictPill } from "@/components/badges"
import type { RunDetail } from "@/lib/types"
import { cn } from "@/lib/utils"
import { Section } from "./shared"

const NOTE = "(not covered by the provided documents)"

export function RequirementsTab({ detail }: { detail: RunDetail }) {
  const reqs = detail.requirements
  if (!reqs) return <p className="text-muted-foreground">No requirements were recorded for this run.</p>
  const topics = detail.groundability?.topics ?? []
  const scale = Math.max(0.5, ...topics.map((t) => t.score))

  return (
    <div className="space-y-10">
      <dl className="grid gap-x-8 gap-y-5 rounded-2xl border bg-card p-6 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <dt className="text-sm text-muted-foreground">Scope</dt>
          <dd className="mt-1 max-w-prose">{reqs.scope}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted-foreground">Audience</dt>
          <dd className="mt-1">{reqs.audience}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted-foreground">Tone</dt>
          <dd className="mt-1">{reqs.tone}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted-foreground">Approved by</dt>
          <dd className="mt-1">{reqs.approved ? "A person, at the checkpoint" : "Nobody: unattended run"}</dd>
        </div>
        {reqs.needs_capabilities.length > 0 && (
          <div>
            <dt className="text-sm text-muted-foreground">Capabilities</dt>
            <dd className="mt-1 text-sm">{reqs.needs_capabilities.join("; ")}</dd>
          </div>
        )}
      </dl>

      <Section
        title="Groundability"
        description={
          <>
            {detail.groundability?.summary} A topic counts as supported only when both the retrieval score and the
            model's check agree.
          </>
        }
      >
        {topics.length === 0 ? (
          <p className="text-sm text-muted-foreground">No groundability check was recorded.</p>
        ) : (
          <div className="overflow-hidden rounded-2xl border">
            <table className="w-full text-sm">
              <thead className="bg-surface-2/50 text-left text-muted-foreground">
                <tr>
                  <th scope="col" className="px-4 py-3 font-medium">Topic</th>
                  <th scope="col" className="hidden px-4 py-3 font-medium sm:table-cell">Retrieval score</th>
                  <th scope="col" className="px-4 py-3 font-medium">Verdict</th>
                </tr>
              </thead>
              <tbody>
                {topics.map((t) => (
                  <tr key={t.topic} className={cn("border-t align-top", t.verdict === "unsupported" && "bg-fail/[0.04]")}>
                    <td className="px-4 py-3">
                      <p className="font-medium">{t.topic}</p>
                      <p className="mt-1 max-w-xl text-xs text-muted-foreground">{t.note}</p>
                    </td>
                    <td className="hidden w-56 px-4 py-3 sm:table-cell" aria-label={`Retrieval score ${t.score.toFixed(2)}`}>
                      <div className="flex items-center gap-3">
                        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted" aria-hidden>
                          <div
                            className={cn("h-full rounded-full", t.verdict === "supported" ? "bg-pass" : t.verdict === "partial" ? "bg-partial" : "bg-fail")}
                            style={{ width: `${Math.max(2, (t.score / scale) * 100)}%` }}
                          />
                        </div>
                        <span className="w-10 text-right tabular">{t.score.toFixed(2)}</span>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <VerdictPill verdict={t.verdict} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Must answer">
          <ul className="space-y-2">
            {reqs.must_answer_topics.map((t) => (
              <li key={t} className="rounded-xl border bg-card px-4 py-2.5 text-sm">{t}</li>
            ))}
          </ul>
        </Section>
        <Section title="Must refuse" description="Highlighted topics were demoted by the guard because the documents don't cover them.">
          <ul className="space-y-2">
            {reqs.must_refuse_topics.map((t) => {
              const demoted = t.endsWith(NOTE)
              return (
                <li key={t} className={cn("rounded-xl border px-4 py-2.5 text-sm", demoted ? "border-partial/40 bg-partial/5" : "bg-card")}>
                  {demoted ? t.replace(NOTE, "").trim() : t}
                  {demoted && <span className="ml-2 text-xs text-partial">demoted: not covered by the documents</span>}
                </li>
              )
            })}
          </ul>
        </Section>
      </div>
    </div>
  )
}
