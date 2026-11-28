import { lazy, type ComponentType } from "react"

/**
 * A code-split page that can be preloaded. Once loaded it renders synchronously (no Suspense
 * flash), which lets a View Transition snapshot the real page instead of a skeleton.
 */
function preloadable(load: () => Promise<ComponentType>) {
  let Loaded: ComponentType | null = null
  let pending: Promise<ComponentType> | null = null
  const preload = () => (pending ??= load().then((c) => (Loaded = c)))
  const Lazy = lazy(() => preload().then((c) => ({ default: c })))
  const Page = () => (Loaded ? <Loaded /> : <Lazy />)
  return Object.assign(Page, { preload })
}

export const DashboardPage = preloadable(() => import("@/pages/Dashboard").then((m) => m.Dashboard))
export const NewBuildPage = preloadable(() => import("@/pages/NewBuild").then((m) => m.NewBuild))
export const LiveBuildPage = preloadable(() => import("@/pages/LiveBuild").then((m) => m.LiveBuild))
export const RunReportPage = preloadable(() => import("@/pages/RunReport").then((m) => m.RunReport))
export const ChatPage = preloadable(() => import("@/pages/Chat").then((m) => m.Chat))
export const AppShellLayout = preloadable(() => import("@/components/AppShell").then((m) => m.AppShell))
