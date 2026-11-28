import { useMutation } from "@tanstack/react-query"
import { m, useReducedMotion } from "framer-motion"
import { ArrowLeft, FileText, Loader2, Play, Upload, X } from "@/components/icons"
import { useId, useRef, useState, type DragEvent } from "react"
import { useNavigate } from "react-router-dom"
import { Pill } from "@/components/badges"
import { ErrorState } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Slider } from "@/components/ui/slider"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { api, useHealth } from "@/lib/api"
import { cn } from "@/lib/utils"

const EXAMPLES = [
  {
    title: "HR policies",
    brief:
      "An assistant that answers Northwind Labs employees' questions about leave, conduct and expense rules, and says clearly when a question isn't covered.",
  },
  {
    title: "Ship spares",
    brief: "Assistant for ship superintendents to find spare parts, compare suppliers and estimate order costs.",
  },
  {
    title: "IT helpdesk",
    brief: "A helpdesk assistant that answers staff questions about laptop setup, VPN access and password resets from the IT handbook.",
  },
]
const ALLOWED = [".pdf", ".md", ".txt", ".csv"]
const STEPS = ["Brief", "Documents", "Settings"] as const

const ext = (name: string) => name.slice(name.lastIndexOf(".")).toLowerCase()
const size = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`)

function Stepper({ step }: { step: number }) {
  return (
    <ol className="flex items-center gap-3" aria-label="Build steps">
      {STEPS.map((label, i) => (
        <li key={label} className="flex items-center gap-3" aria-current={i === step ? "step" : undefined}>
          <span
            className={cn(
              "grid size-7 place-items-center rounded-full border text-xs font-medium tabular",
              i < step && "border-primary bg-primary text-primary-foreground",
              i === step && "border-primary text-link",
              i > step && "text-muted-foreground",
            )}
          >
            {i + 1}
          </span>
          <span className={cn("text-sm", i === step ? "font-medium" : "text-muted-foreground")}>{label}</span>
          {i < STEPS.length - 1 && <span aria-hidden className="h-px w-6 bg-border sm:w-10" />}
        </li>
      ))}
    </ol>
  )
}

export function NewBuild() {
  const navigate = useNavigate()
  const reduce = useReducedMotion()
  const { data: health } = useHealth()
  const maxFiles = health?.limits.max_files ?? 15
  const maxMb = health?.limits.max_upload_mb ?? 20

  const [step, setStep] = useState(0)
  const [brief, setBrief] = useState("")
  const [files, setFiles] = useState<File[]>([])
  const [fileError, setFileError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [auto, setAuto] = useState(true)
  const [iters, setIters] = useState(3)
  const [budget, setBudget] = useState(250)
  const input = useRef<HTMLInputElement>(null)
  const briefId = useId()

  const total = files.reduce((n, f) => n + f.size, 0)
  const briefOk = brief.trim().length >= 20

  const addFiles = (incoming: FileList | File[]) => {
    const list = Array.from(incoming)
    const bad = list.find((f) => !ALLOWED.includes(ext(f.name)))
    if (bad) return setFileError(`"${bad.name}" isn't supported. Use PDF, Markdown, text or CSV files.`)
    const merged = [...files, ...list.filter((f) => !files.some((g) => g.name === f.name && g.size === f.size))]
    if (merged.length > maxFiles) return setFileError(`Up to ${maxFiles} files per build.`)
    if (merged.reduce((n, f) => n + f.size, 0) > maxMb * 1024 * 1024) return setFileError(`Uploads are limited to ${maxMb} MB in total.`)
    setFileError(null)
    setFiles(merged)
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files)
  }

  const start = useMutation({
    mutationFn: () => {
      const form = new FormData()
      form.append("brief", brief.trim())
      form.append("auto", String(auto))
      form.append("max_iters", String(iters))
      form.append("max_llm_calls", String(budget))
      files.forEach((f) => form.append("files", f, f.name))
      return api.createBuild(form)
    },
    onSuccess: (data) => navigate(`/builds/${data.run_id}`),
  })

  const canNext = step === 0 ? briefOk : step === 1 ? files.length > 0 : true

  return (
    <div className="mx-auto max-w-3xl space-y-8">
      <header className="space-y-5">
        <h1 className="text-3xl font-semibold tracking-tight">New build</h1>
        <Stepper step={step} />
      </header>

      <m.section
        key={step}
        initial={reduce ? false : { opacity: 0, x: 12 }}
        animate={{ opacity: 1, x: 0 }}
        transition={{ duration: 0.18 }}
        className="rounded-2xl border bg-card p-6 sm:p-8"
      >
        {step === 0 && (
          <div className="space-y-5">
            <div>
              <Label htmlFor={briefId} className="text-base">
                What should the agent do?
              </Label>
              <p className="mt-1 text-sm text-muted-foreground">One paragraph: who uses it, what it answers, what it must stay away from.</p>
            </div>
            <Textarea
              id={briefId}
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
              rows={5}
              maxLength={4000}
              placeholder="An assistant that answers our staff's questions about…"
              className="text-base"
            />
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>{briefOk ? "Looks good." : "At least 20 characters."}</span>
              <span className="tabular">{brief.length}/4000</span>
            </div>
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">Or start from an example</p>
              <div className="grid gap-2 sm:grid-cols-3">
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex.title}
                    type="button"
                    onClick={() => setBrief(ex.brief)}
                    className="rounded-xl border p-3 text-left transition-colors hover:border-primary/50 hover:bg-accent/50"
                  >
                    <span className="block text-sm font-medium">{ex.title}</span>
                    <span className="mt-1 line-clamp-3 block text-xs text-muted-foreground">{ex.brief}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="space-y-5">
            <div>
              <p className="text-base font-medium">Documents the agent answers from</p>
              <p className="mt-1 text-sm text-muted-foreground">
                PDF, Markdown, text or CSV. Up to {maxFiles} files and {maxMb} MB. Scanned PDFs without a text layer can't be read.
              </p>
            </div>
            <div
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              className={cn(
                "flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed px-6 py-10 text-center transition-colors",
                dragging ? "border-primary bg-primary/5" : "hover:border-primary/40",
              )}
            >
              <Upload className="size-6 text-muted-foreground" aria-hidden />
              <p className="text-sm">Drag files here, or</p>
              <Button type="button" variant="outline" onClick={() => input.current?.click()}>
                Choose files
              </Button>
              <input
                ref={input}
                type="file"
                multiple
                accept={ALLOWED.join(",")}
                className="sr-only"
                onChange={(e) => {
                  if (e.target.files) addFiles(e.target.files)
                  e.target.value = ""
                }}
                aria-label="Choose documents"
              />
            </div>
            {fileError && <p role="alert" className="text-sm text-fail">{fileError}</p>}
            {files.length > 0 && (
              <ul className="flex flex-wrap gap-2" aria-label="Selected files">
                {files.map((f) => (
                  <li key={f.name + f.size} className="flex items-center gap-2 rounded-full border bg-surface-2/60 py-1 pl-3 pr-1 text-sm">
                    <FileText className="size-3.5 text-muted-foreground" aria-hidden />
                    <span className="max-w-48 truncate">{f.name}</span>
                    <span className="text-xs text-muted-foreground tabular">{size(f.size)}</span>
                    <button
                      type="button"
                      onClick={() => setFiles(files.filter((g) => g !== f))}
                      className="grid size-6 place-items-center rounded-full text-muted-foreground hover:bg-accent hover:text-foreground"
                      aria-label={`Remove ${f.name}`}
                    >
                      <X className="size-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {files.length > 0 && (
              <p className="text-xs text-muted-foreground tabular">
                {files.length} file{files.length === 1 ? "" : "s"}, {size(total)} of {maxMb} MB
              </p>
            )}
          </div>
        )}

        {step === 2 && (
          <div className="space-y-8">
            <div className="flex items-start justify-between gap-6">
              <div>
                <Label htmlFor="auto" className="text-base">
                  Answer clarifying questions automatically
                </Label>
                <p className="mt-1 max-w-md text-sm text-muted-foreground">
                  {auto
                    ? "The model picks sensible defaults and the build runs straight through."
                    : "You'll answer the questions and approve the requirements before the agent is generated."}
                </p>
              </div>
              <Switch id="auto" checked={auto} onCheckedChange={setAuto} />
            </div>

            <div className="space-y-3">
              <div className="flex items-baseline justify-between">
                <Label className="text-base">Optimisation rounds</Label>
                <span className="text-sm tabular">{iters}</span>
              </div>
              <Slider value={[iters]} min={0} max={6} step={1} onValueChange={(v) => setIters(v[0] ?? 3)} aria-label="Optimisation rounds" />
              <p className="text-sm text-muted-foreground">Each round tries one fix and keeps it only if the score goes up.</p>
            </div>

            <div className="space-y-3">
              <div className="flex items-baseline justify-between">
                <Label className="text-base">Call budget</Label>
                <span className="text-sm tabular">{budget} calls</span>
              </div>
              <Slider value={[budget]} min={50} max={1000} step={50} onValueChange={(v) => setBudget(v[0] ?? 250)} aria-label="LLM call budget" />
              <p className="text-sm text-muted-foreground">
                The build stops cleanly at this many model calls and still writes its report. A full build usually takes
                5 to 15 minutes on a free API tier.
              </p>
            </div>

            {health && !health.llm_reachable && (
              <div className="rounded-xl border border-partial/30 bg-partial/5 p-4 text-sm">
                <p className="font-medium text-partial">The model isn't reachable right now</p>
                <p className="mt-1 text-muted-foreground">{health.reason}</p>
              </div>
            )}
            {start.error && <ErrorState title="The build didn't start" error={start.error} />}
          </div>
        )}
      </m.section>

      <div className="flex items-center justify-between">
        <Button variant="ghost" onClick={() => setStep((s) => s - 1)} disabled={step === 0}>
          <ArrowLeft /> Back
        </Button>
        <div className="flex items-center gap-3">
          {step === 2 && files.length > 0 && <Pill className="hidden sm:inline-flex">{files.length} documents</Pill>}
          {step < 2 ? (
            <Button onClick={() => setStep((s) => s + 1)} disabled={!canNext}>
              Continue
            </Button>
          ) : (
            <Button onClick={() => start.mutate()} disabled={start.isPending || !briefOk || !files.length}>
              {start.isPending ? <Loader2 className="animate-spin" /> : <Play />}
              Start build
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}
