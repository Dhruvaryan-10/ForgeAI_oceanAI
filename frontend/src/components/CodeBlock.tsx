import { Check, Copy } from "@/components/icons"
import { Button } from "@/components/ui/button"
import { useCopy } from "@/lib/useCopy"
import { cn } from "@/lib/utils"

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, copy] = useCopy()
  return (
    <Button variant="ghost" size="sm" onClick={() => copy(text)} aria-label={copied ? "Copied" : label}>
      {copied ? <Check /> : <Copy />}
      <span className="sr-only sm:not-sr-only">{copied ? "Copied" : label}</span>
    </Button>
  )
}

export function CodeBlock({ code, title, className, maxHeight = 480 }: { code: string; title?: string; className?: string; maxHeight?: number }) {
  return (
    <div className={cn("overflow-hidden rounded-2xl border bg-surface-2/50", className)}>
      <div className="flex items-center justify-between border-b px-4 py-2">
        <span className="text-xs text-muted-foreground">{title}</span>
        <CopyButton text={code} />
      </div>
      <pre className="overflow-auto p-4 font-mono text-[12.5px] leading-relaxed whitespace-pre-wrap" style={{ maxHeight }}>
        {code}
      </pre>
    </div>
  )
}
