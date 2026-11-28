import { animate, m, useInView, useMotionValue, useReducedMotion, useTransform } from "framer-motion"
import { useEffect, useRef, type ReactNode } from "react"
import { cn } from "@/lib/utils"

/** One easing curve for the whole app: fast out, long settle. */
export const EASE = [0.22, 1, 0.36, 1] as const

/** Mounts its children only once they come into view, so chart animations play when seen. */
export function WhenVisible({ children, className }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const seen = useInView(ref, { once: true, margin: "0px 0px -15% 0px" })
  return (
    <div ref={ref} className={className}>
      {seen ? children : null}
    </div>
  )
}

/** A number that ticks to its new value instead of jumping. */
export function Counter({ value, format = (n) => String(Math.round(n)), className }: { value: number; format?: (n: number) => string; className?: string }) {
  const reduce = useReducedMotion()
  const mv = useMotionValue(reduce ? value : 0)
  const text = useTransform(mv, format)
  useEffect(() => {
    if (reduce) {
      mv.set(value)
      return
    }
    const controls = animate(mv, value, { duration: 0.8, ease: EASE })
    return () => controls.stop()
  }, [mv, value, reduce])
  return <m.span className={cn("tabular", className)}>{text}</m.span>
}
