import { m, useInView } from "framer-motion"
import { useRef } from "react"
import { Counter, EASE } from "@/components/motion"
import { pct } from "@/lib/format"
import { cn } from "@/lib/utils"

interface Props {
  passed: number | null | undefined
  total: number | null | undefined
  size?: number
  stroke?: number
  className?: string
  label?: string
}

/**
 * Pass rate as a ring that fills to its value the first time it is seen. The number uses the same
 * floor rule as the report (never a rounded-up 100%).
 */
export function ScoreRing({ passed, total, size = 64, stroke = 6, className, label }: Props) {
  const ref = useRef<HTMLDivElement>(null)
  const seen = useInView(ref, { once: true })
  const r = (size - stroke) / 2
  const ratio = passed != null && total ? passed / total : 0
  const text = pct(passed, total)
  const value = Number.parseInt(text, 10) || 0
  return (
    <div ref={ref} className={cn("relative inline-grid shrink-0 place-items-center", className)} style={{ width: size, height: size }}>
      <span className="sr-only">{total ? `${passed} of ${total} cases passed (${text})` : "No score yet"}</span>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} className="stroke-muted" />
        {total ? (
          <m.circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            strokeWidth={stroke}
            strokeLinecap="round"
            className="stroke-primary"
            initial={{ pathLength: 0 }}
            animate={{ pathLength: seen ? ratio : 0 }}
            transition={{ duration: 1.1, ease: EASE }}
          />
        ) : null}
      </svg>
      <span className="absolute inset-0 grid place-items-center" aria-hidden>
        <span className="text-center leading-none">
          <span className="block font-semibold" style={{ fontSize: Math.max(12, size * 0.22) }}>
            {total ? <Counter value={seen ? value : 0} format={(n) => `${Math.round(n)}%`} /> : "-"}
          </span>
          {label && <span className="mt-1 block text-[11px] text-muted-foreground">{label}</span>}
        </span>
      </span>
    </div>
  )
}
