import { createContext, useContext } from "react"

export type Theme = "dark" | "light"
export const THEME_STORAGE_KEY = "forgeai-theme-v2" // v2: light became the default

export const ThemeContext = createContext<{ theme: Theme; toggle: () => void }>({ theme: "dark", toggle: () => {} })

export function useTheme() {
  return useContext(ThemeContext)
}
