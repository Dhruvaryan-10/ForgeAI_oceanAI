import { useTheme } from "./theme"

const NAMES = ["chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "pass", "partial", "fail", "border", "card", "popover", "popover-foreground", "muted-foreground", "accent"] as const
export type ChartColors = Record<(typeof NAMES)[number], string>

/**
 * Concrete colour values for charts. Recharts writes fills/strokes as SVG attributes, where
 * CSS custom properties (var(--x)) aren't resolved, so read the theme's computed values.
 * Subscribing to the theme re-renders charts on toggle; the provider flips the `dark` class
 * before that render, so the values read here are already the new theme's.
 */
export function useChartColors(): ChartColors {
  useTheme()
  const style = getComputedStyle(document.documentElement)
  const out = {} as ChartColors
  for (const name of NAMES) out[name] = style.getPropertyValue(`--${name}`).trim() || "#888"
  return out
}
