import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react"
import { THEME_STORAGE_KEY, ThemeContext, type Theme } from "@/lib/theme"

function initialTheme(): Theme {
  const saved = typeof localStorage !== "undefined" ? localStorage.getItem(THEME_STORAGE_KEY) : null
  return saved === "dark" ? "dark" : "light" // light-first
}

function applyClass(theme: Theme) {
  document.documentElement.classList.toggle("dark", theme === "dark")
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(initialTheme)

  useEffect(() => {
    applyClass(theme) // keeps the DOM in sync on first load
    localStorage.setItem(THEME_STORAGE_KEY, theme)
  }, [theme])

  const toggle = useCallback(() => {
    setTheme((t) => {
      const next: Theme = t === "dark" ? "light" : "dark"
      // Flip the class now, not in the effect, so components reading computed colours
      // during the re-render (charts) already see the new theme.
      applyClass(next)
      return next
    })
  }, [])
  const value = useMemo(() => ({ theme, toggle }), [theme, toggle])
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}
