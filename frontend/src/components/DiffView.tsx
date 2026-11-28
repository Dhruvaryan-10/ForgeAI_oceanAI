import { diffLines } from "diff"
import { useMemo } from "react"
import { cn } from "@/lib/utils"

/** Line diff of two texts: additions green, removals red, unchanged context dimmed. */
export function DiffView({ before, after, className }: { before: string; after: string; className?: string }) {
  const parts = useMemo(() => diffLines(before, after), [before, after])
  const changed = parts.some((p) => p.added || p.removed)
  if (!changed) {
    return <p className={cn("rounded-xl border p-4 text-sm text-muted-foreground", className)}>No differences.</p>
  }
  return (
    <pre className={cn("max-h-[520px] overflow-auto rounded-2xl border bg-surface-2/50 p-4 font-mono text-[12.5px] leading-relaxed", className)}>
      {parts.map((part, i) => {
        const lines = part.value.replace(/\n$/, "").split("\n")
        return lines.map((line, j) => (
          <div
            key={`${i}-${j}`}
            className={cn(
              "whitespace-pre-wrap px-2",
              part.added && "bg-pass/10 text-pass",
              part.removed && "bg-fail/10 text-fail line-through decoration-fail/40",
              !part.added && !part.removed && "text-muted-foreground",
            )}
          >
            <span aria-hidden className="mr-2 select-none opacity-60">
              {part.added ? "+" : part.removed ? "-" : " "}
            </span>
            {line || " "}
          </div>
        ))
      })}
    </pre>
  )
}

/** Renders a unified-diff string (as stored in optimization.json) with the same colours. */
export function UnifiedDiff({ diff, className }: { diff: string; className?: string }) {
  return (
    <pre className={cn("max-h-[420px] overflow-auto rounded-2xl border bg-surface-2/50 p-4 font-mono text-[12.5px] leading-relaxed", className)}>
      {diff.split("\n").map((line, i) => (
        <div
          key={i}
          className={cn(
            "whitespace-pre-wrap px-2",
            line.startsWith("+") && !line.startsWith("+++") && "bg-pass/10 text-pass",
            line.startsWith("-") && !line.startsWith("---") && "bg-fail/10 text-fail",
            (line.startsWith("@@") || line.startsWith("+++") || line.startsWith("---")) && "text-muted-foreground",
          )}
        >
          {line || " "}
        </div>
      ))}
    </pre>
  )
}
