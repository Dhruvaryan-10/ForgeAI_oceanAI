import { useMutation } from "@tanstack/react-query"
import { AnimatePresence, m, useReducedMotion } from "framer-motion"
import { AlertTriangle, ArrowUp, Ban, Bot, FileText, MessagesSquare, Trash2, Wrench } from "@/components/icons"
import { useEffect, useMemo, useRef, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { Pill } from "@/components/badges"
import { CopyButton } from "@/components/CodeBlock"
import { EmptyState, ErrorState } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { api, useRun, useRuns } from "@/lib/api"
import { toolLabel } from "@/lib/format"
import type { ChatReply } from "@/lib/types"
import { cn } from "@/lib/utils"

const SPRING = { type: "spring", stiffness: 380, damping: 30, mass: 0.8 } as const
const bubble = { initial: { opacity: 0, y: 12, scale: 0.98 }, animate: { opacity: 1, y: 0, scale: 1 }, transition: SPRING }
const expand = {
  initial: { opacity: 0, height: 0 },
  animate: { opacity: 1, height: "auto" },
  exit: { opacity: 0, height: 0 },
  transition: { duration: 0.28, ease: [0.22, 1, 0.36, 1] },
} as const

/** Three dots while the agent searches its documents. */
function TypingIndicator() {
  return (
    <m.output {...bubble} className="flex items-center gap-3 text-sm text-muted-foreground">
      <span className="flex h-9 items-center gap-1 rounded-2xl border bg-card px-4" aria-hidden>
        {[0, 1, 2].map((i) => (
          <m.span
            key={i}
            className="size-1.5 rounded-full bg-muted-foreground"
            animate={{ y: [0, -3, 0], opacity: [0.4, 1, 0.4] }}
            transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15, ease: "easeInOut" }}
          />
        ))}
      </span>
      Searching the documents…
    </m.output>
  )
}

type Message = { role: "user"; content: string } | { role: "assistant"; content: string; reply: ChatReply }

/** Reveals text word by word once, the way a streamed answer would arrive. */
function useReveal(text: string, enabled: boolean) {
  const reduce = useReducedMotion()
  const words = text.split(/(\s+)/)
  const [shown, setShown] = useState(enabled && !reduce ? 0 : words.length)
  useEffect(() => {
    if (!enabled || reduce) return
    const t = window.setInterval(() => setShown((n) => (n >= words.length ? n : n + 2)), 22)
    return () => window.clearInterval(t)
  }, [enabled, reduce, words.length])
  return shown >= words.length ? text : words.slice(0, shown).join("")
}

const CONFIDENCE_TONE = { high: "pass", medium: "partial", low: "fail" } as const

function AssistantMessage({ reply, animate }: { reply: ChatReply; animate: boolean }) {
  const text = useReveal(reply.answer, animate)
  const [openSource, setOpenSource] = useState<number | null>(null)
  const done = text === reply.answer
  return (
    <m.div {...bubble} className="flex gap-3">
      <span className="mt-1 grid size-7 shrink-0 place-items-center rounded-lg bg-primary/15 text-link" aria-hidden>
        <Bot className="size-4" />
      </span>
      <div className="min-w-0 flex-1 space-y-3">
        <div className={cn("rounded-2xl px-4 py-3", reply.refused ? "border border-dashed border-partial/50 bg-partial/5" : "rounded-2xl border bg-card")}>
          {reply.refused && (
            <p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-partial">
              <Ban className="size-3.5" aria-hidden /> Refused
            </p>
          )}
          <p className="whitespace-pre-wrap leading-relaxed">{text}</p>
        </div>

        <AnimatePresence initial={false}>
        {done && (
          <m.div key="extras" {...expand} className="space-y-3 overflow-hidden">
            {reply.tool_calls.length > 0 && (
              <ul className="space-y-2" aria-label="Tool calls">
                {reply.tool_calls.map((t, i) => (
                  <li key={i} className="rounded-xl border bg-surface-2/50 p-3 text-sm">
                    <p className="flex items-center gap-2 font-medium">
                      <Wrench className="size-3.5 text-muted-foreground" aria-hidden /> {toolLabel(t.name)}
                    </p>
                    <p className="mt-1 font-mono text-xs text-muted-foreground">{JSON.stringify(t.args)}</p>
                    <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-xs">{t.result}</pre>
                  </li>
                ))}
              </ul>
            )}

            {reply.sources.length > 0 && (
              <div className="space-y-2">
                <div className="flex flex-wrap gap-2">
                  {reply.sources.map((s, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => setOpenSource(openSource === i ? null : i)}
                      aria-expanded={openSource === i}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition-colors hover:border-primary/50",
                        openSource === i && "border-primary/60 bg-primary/10 text-link",
                      )}
                    >
                      <FileText className="size-3.5" aria-hidden /> {s.doc}
                    </button>
                  ))}
                </div>
                <AnimatePresence initial={false} mode="wait">
                  {openSource !== null && reply.sources[openSource] && (
                    <m.blockquote
                      key={openSource}
                      {...expand}
                      className="overflow-hidden rounded-xl border-l-2 border-primary/60 bg-surface-2/50 text-sm"
                    >
                      <p className="px-4 py-3">"{reply.sources[openSource]!.quote}"</p>
                    </m.blockquote>
                  )}
                </AnimatePresence>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2">
              {!reply.refused && <Pill tone={CONFIDENCE_TONE[reply.confidence] ?? "muted"}>Confidence: {reply.confidence}</Pill>}
              {!reply.refused && reply.sources.length === 0 && <Pill tone="partial">No verified source</Pill>}
              <CopyButton text={reply.answer} />
            </div>

            {reply.warnings.length > 0 && (
              <ul className="space-y-1 text-xs text-partial">
                {reply.warnings.map((w, i) => (
                  <li key={i} className="flex gap-1.5">
                    <AlertTriangle className="mt-0.5 size-3 shrink-0" aria-hidden /> {w}
                  </li>
                ))}
              </ul>
            )}
          </m.div>
        )}
        </AnimatePresence>
      </div>
    </m.div>
  )
}

export function Chat() {
  const { id = "" } = useParams()
  const navigate = useNavigate()
  const { data: runs, isLoading: runsLoading, error: runsError } = useRuns()
  const agents = useMemo(() => runs?.filter((r) => r.has_agent) ?? [], [runs])
  const firstAgent = agents[0]?.id
  const { data: detail } = useRun(id)
  const [threads, setThreads] = useState<Record<string, Message[]>>({})
  const [draft, setDraft] = useState("")
  const bottom = useRef<HTMLDivElement>(null)
  const messages = threads[id] ?? []

  useEffect(() => {
    if (!id && firstAgent) navigate(`/chat/${firstAgent}`, { replace: true })
  }, [id, firstAgent, navigate])

  const count = messages.length
  useEffect(() => {
    if (count) bottom.current?.scrollIntoView({ block: "end" })
  }, [count])

  const send = useMutation({
    mutationFn: (message: string) => {
      const history = messages.map((msg) => ({ role: msg.role, content: msg.content }))
      return api.chat(id, message, history)
    },
    onMutate: (message) => setThreads((t) => ({ ...t, [id]: [...(t[id] ?? []), { role: "user", content: message }] })),
    onSuccess: (reply) =>
      setThreads((t) => ({ ...t, [id]: [...(t[id] ?? []), { role: "assistant", content: reply.answer, reply }] })),
  })

  const submit = (text: string) => {
    const message = text.trim()
    if (!message || send.isPending || !id) return
    setDraft("")
    send.mutate(message)
  }

  if (runsError) return <ErrorState title="Couldn't load agents" error={runsError} />
  if (!runsLoading && agents.length === 0) {
    return (
      <EmptyState
        icon={MessagesSquare}
        title="No agents to chat with yet"
        action={
          <Button asChild>
            <Link to="/new">Start a build</Link>
          </Button>
        }
      >
        Every finished build produces an agent you can talk to here.
      </EmptyState>
    )
  }

  const suggestions = (detail?.agent?.must_answer_topics ?? []).slice(0, 4)
  const current = agents.find((a) => a.id === id)

  return (
    <div className="mx-auto flex min-h-[calc(100dvh-8rem)] max-w-3xl flex-col">
      <header className="flex flex-wrap items-center justify-between gap-3 pb-6">
        <Select value={id} onValueChange={(v) => navigate(`/chat/${v}`)}>
          <SelectTrigger className="w-72 max-w-full" aria-label="Agent">
            <SelectValue placeholder="Pick an agent" />
          </SelectTrigger>
          <SelectContent>
            {agents.map((a) => (
              <SelectItem key={a.id} value={a.id}>
                {a.name}
                {a.showcase ? " (showcase)" : ""}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="flex items-center gap-2">
          {current && (
            <Button asChild variant="ghost" size="sm">
              <Link to={`/runs/${current.id}`}>Report</Link>
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={() => setThreads((t) => ({ ...t, [id]: [] }))} disabled={!messages.length}>
            <Trash2 /> Clear
          </Button>
        </div>
      </header>

      <div className="flex-1 space-y-6" aria-live="polite">
        {messages.length === 0 && (
          <div className="space-y-5 py-10">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight">{current?.name ?? "Chat"}</h1>
              <p className="mt-2 max-w-prose text-muted-foreground">
                It answers only from its documents, cites what it used, and declines anything they don't cover.
              </p>
            </div>
            {suggestions.length > 0 && (
              <div className="grid gap-2 sm:grid-cols-2">
                {suggestions.map((topic) => {
                  const q = `What should I know about ${topic}?`
                  return (
                    <button
                      key={topic}
                      type="button"
                      onClick={() => submit(q)}
                      className="rounded-2xl border bg-card px-4 py-3 text-left text-sm hover:border-primary/50"
                    >
                      {q}
                    </button>
                  )
                })}
              </div>
            )}
          </div>
        )}
        {messages.map((msg, i) =>
          msg.role === "user" ? (
            <m.div key={i} {...bubble} className="flex origin-bottom-right justify-end">
              <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-primary px-4 py-2.5 text-primary-foreground">{msg.content}</p>
            </m.div>
          ) : (
            <AssistantMessage key={i} reply={msg.reply} animate={i === messages.length - 1} />
          ),
        )}
        {send.isPending && <TypingIndicator />}
        {send.error && <ErrorState title="No answer" error={send.error} />}
        <div ref={bottom} />
      </div>

      <form
        className="sticky bottom-0 mt-6 bg-gradient-to-t from-background via-background to-transparent pt-4 pb-2 max-md:pl-[4.5rem] max-md:pb-5"
        onSubmit={(e) => {
          e.preventDefault()
          submit(draft)
        }}
      >
        <div className="rounded-2xl border bg-card flex items-end gap-2 p-2 focus-within:border-primary/50">
          <Textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault()
                submit(draft)
              }
            }}
            rows={1}
            maxLength={2000}
            placeholder={current ? `Ask ${current.name}` : "Ask a question"}
            className="max-h-40 min-h-10 resize-none border-0 bg-transparent shadow-none focus-visible:ring-0"
            aria-label="Message"
          />
          <Button type="submit" size="icon" disabled={!draft.trim() || send.isPending || !id} aria-label="Send">
            <ArrowUp />
          </Button>
        </div>
        <p className="mt-2 text-center text-xs text-muted-foreground">Enter to send, Shift and Enter for a new line.</p>
      </form>
    </div>
  )
}
