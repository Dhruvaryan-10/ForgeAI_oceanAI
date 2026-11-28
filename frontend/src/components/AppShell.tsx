import { AnimatePresence, m } from "framer-motion"
import { Popover } from "radix-ui"
import { useState, type ReactNode } from "react"
import { Link, NavLink, Outlet, useLocation } from "react-router-dom"
import { Backdrop } from "@/components/Backdrop"
import { Logo, LogoMark, ThemeToggle } from "@/components/brand"
import { FileBarChart, LayoutGrid, MessagesSquare, Plus, X } from "@/components/icons"
import { EASE } from "@/components/motion"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { useHealth, useRuns } from "@/lib/api"
import { cn } from "@/lib/utils"

const NAV = [
  { to: "/app", label: "Agents", icon: LayoutGrid, end: true },
  { to: "/chat", label: "Chat", icon: MessagesSquare, end: false },
]

function ModelStatus() {
  const { data, isError } = useHealth()
  const ok = data?.llm_reachable
  return (
    <div className="flex items-start gap-2.5 text-sm">
      <span
        aria-hidden
        className={cn("mt-1.5 size-2 shrink-0 rounded-full", isError || (data && !ok) ? "bg-fail" : ok ? "bg-pass" : "bg-muted-foreground")}
      />
      <p className="min-w-0 text-muted-foreground">
        {isError ? (
          "The ForgeAI server is not reachable."
        ) : !data ? (
          "Checking the model…"
        ) : ok ? (
          <>
            <span className="text-foreground">{data.gen_model}</span> answers, <span className="text-foreground">{data.judge_model}</span>{" "}
            judges.
          </>
        ) : (
          data.reason
        )}
      </p>
    </div>
  )
}

function RecentRuns() {
  const { data } = useRuns()
  const recent = (data ?? []).filter((r) => r.total).slice(0, 3)
  if (!recent.length) return null
  return (
    <div>
      <p className="px-3 pb-1.5 text-sm text-muted-foreground">Reports</p>
      <ul>
        {recent.map((r) => (
          <li key={r.id}>
            <Link to={`/runs/${r.id}`} className="flex items-center gap-2.5 rounded-xl px-3 py-2 text-[15px] hover:bg-accent">
              <FileBarChart className="size-[18px] shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1 truncate">{r.name}</span>
              <span className="text-sm text-muted-foreground tabular">
                {r.passed}/{r.total}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

/**
 * The app's navigation lives behind one floating button in the bottom-left corner, so pages get the
 * full width. It opens a panel with the same links a sidebar would hold. Esc or a click outside closes it.
 */
function NavDock() {
  const { pathname } = useLocation()
  // Open only on the page it was opened on, so following a link closes it.
  const [openOn, setOpenOn] = useState<string | null>(null)
  const open = openOn === pathname
  const setOpen = (v: boolean) => setOpenOn(v ? pathname : null)

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          type="button"
          aria-label={open ? "Close navigation" : "Open navigation"}
          className="fixed bottom-5 left-5 z-40 grid size-14 place-items-center rounded-full bg-char text-ash shadow-[0_14px_30px_-10px_rgb(42_14_0/0.6)] ring-1 ring-white/10 transition-transform hover:scale-[1.04] active:scale-95 dark:bg-ash dark:text-char"
        >
          <AnimatePresence mode="popLayout" initial={false}>
            <m.span
              key={open ? "x" : "mark"}
              className="grid place-items-center"
              initial={{ rotate: -90, scale: 0.5, opacity: 0 }}
              animate={{ rotate: 0, scale: 1, opacity: 1 }}
              exit={{ rotate: 90, scale: 0.5, opacity: 0 }}
              transition={{ duration: 0.25, ease: EASE }}
            >
              {open ? <X className="size-6" weight="bold" /> : <LogoMark className="size-8" />}
            </m.span>
          </AnimatePresence>
        </button>
      </Popover.Trigger>
      <AnimatePresence>
        {open && (
          <Popover.Portal forceMount>
            <Popover.Content forceMount side="top" align="start" sideOffset={14} collisionPadding={16} asChild>
              <m.div
                className="z-50 w-[min(20rem,calc(100vw-2rem))] origin-bottom-left space-y-4 rounded-3xl border bg-popover p-3 text-popover-foreground shadow-[0_30px_60px_-20px_rgb(42_14_0/0.35)]"
                initial={{ opacity: 0, scale: 0.9, y: 12 }}
                animate={{ opacity: 1, scale: 1, y: 0 }}
                exit={{ opacity: 0, scale: 0.94, y: 8 }}
                transition={{ duration: 0.28, ease: EASE }}
              >
                <div className="flex items-center justify-between px-2 pt-1">
                  <Logo />
                  <ThemeToggle />
                </div>
                <Link
                  to="/new"
                  className="flex h-11 items-center gap-2 rounded-xl bg-primary px-3 font-medium text-primary-foreground transition-colors hover:bg-primary/85"
                >
                  <Plus weight="bold" className="size-[18px]" aria-hidden /> New build
                </Link>
                <nav aria-label="Main">
                  <ul>
                    {NAV.map(({ to, label, icon: Icon, end }) => (
                      <li key={to}>
                        <NavLink
                          to={to}
                          end={end}
                          className={({ isActive }) =>
                            cn(
                              "flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-[15px] transition-colors",
                              isActive ? "bg-accent font-medium" : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
                            )
                          }
                        >
                          <Icon className="size-[18px]" aria-hidden /> {label}
                        </NavLink>
                      </li>
                    ))}
                  </ul>
                </nav>
                <RecentRuns />
                <div className="border-t px-3 pt-3 pb-1">
                  <ModelStatus />
                </div>
              </m.div>
            </Popover.Content>
          </Popover.Portal>
        )}
      </AnimatePresence>
    </Popover.Root>
  )
}

export function AppShell({ children }: { children?: ReactNode }) {
  return (
    <TooltipProvider delayDuration={200}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-card focus:px-3 focus:py-2">
        Skip to content
      </a>
      <Backdrop />
      <header className="sticky top-0 z-30 bg-ember text-char shadow-[0_1px_0_rgb(42_14_0/0.12)]">
        <div className="mx-auto flex h-14 max-w-[88rem] items-center justify-between gap-4 px-5 sm:px-10">
          <Logo />
          <ThemeToggle className="text-char hover:bg-char/10 hover:text-char" />
        </div>
      </header>
      <main id="main" className="mx-auto min-w-0 max-w-[88rem] px-5 pt-8 pb-32 sm:px-10 lg:pt-12">
        {children ?? <Outlet />}
      </main>
      <NavDock />
      <Toaster />
    </TooltipProvider>
  )
}
