import { Compass } from "@/components/icons"
import { Suspense, useLayoutEffect, type ComponentType } from "react"
import { Link, Route, Routes, useLocation } from "react-router-dom"
import { EmptyState, PageSkeleton } from "@/components/states"
import { Button } from "@/components/ui/button"
import { AppShellLayout, ChatPage, DashboardPage, LiveBuildPage, NewBuildPage, RunReportPage } from "@/lib/pages"
import { Landing } from "@/pages/Landing"

function NotFound() {
  return (
    <EmptyState
      icon={Compass}
      title="There's nothing at this address"
      action={
        <Button asChild>
          <Link to="/app">Go to the dashboard</Link>
        </Button>
      }
    >
      The link may point to a run that was removed.
    </EmptyState>
  )
}

/** New pages open at the top. Layout effect, so a View Transition snapshots the scrolled page. */
function ScrollToTop() {
  const { pathname } = useLocation()
  useLayoutEffect(() => {
    if (pathname) window.scrollTo(0, 0)
  }, [pathname])
  return null
}

const page = (Page: ComponentType) => (
  <Suspense fallback={<PageSkeleton />}>
    <Page />
  </Suspense>
)

// The landing page loads first; every app page is its own chunk, loaded on demand.
export default function App() {
  return (
    <>
      <ScrollToTop />
      <Routes>
        <Route index element={<Landing />} />
        <Route element={<Suspense fallback={null}><AppShellLayout /></Suspense>}>
          <Route path="app" element={page(DashboardPage)} />
          <Route path="new" element={page(NewBuildPage)} />
          <Route path="builds/:id" element={page(LiveBuildPage)} />
          <Route path="runs/:id" element={page(RunReportPage)} />
          <Route path="chat" element={page(ChatPage)} />
          <Route path="chat/:id" element={page(ChatPage)} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </>
  )
}
