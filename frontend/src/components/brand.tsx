import { Link } from "react-router-dom"
import { Moon, Sun } from "@/components/icons"
import { useTheme } from "@/lib/theme"
import { cn } from "@/lib/utils"

/** Three pills cooling from ember to ash: the same mark as the favicon and the landing stack. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={cn("size-7 shrink-0", className)}>
      <rect width="32" height="32" rx="8" fill="#2A0E00" />
      <rect x="7" y="7.5" width="18" height="4.6" rx="2.3" fill="#FF6A00" />
      <rect x="7" y="13.7" width="18" height="4.6" rx="2.3" fill="#FFB360" />
      <rect x="7" y="19.9" width="18" height="4.6" rx="2.3" fill="#FFE2C2" />
    </svg>
  )
}

export function Logo() {
  return (
    <Link to="/" aria-label="ForgeAI home" className="flex w-fit items-center gap-2.5 rounded-lg text-[17px] font-semibold tracking-[-0.02em]">
      <LogoMark />
      ForgeAI
    </Link>
  )
}

export function ThemeToggle({ className }: { className?: string }) {
  const { theme, toggle } = useTheme()
  const next = theme === "dark" ? "light" : "dark"
  return (
    <button
      type="button"
      onClick={toggle}
      className={cn("grid size-9 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground", className)}
      aria-label={`Switch to ${next} mode`}
    >
      {theme === "dark" ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}
    </button>
  )
}
