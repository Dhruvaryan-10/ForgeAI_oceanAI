import { LazyMotion, MotionConfig } from "framer-motion"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"
import { ApiError } from "@/lib/api"
import { ThemeProvider } from "@/components/ThemeProvider"
import App from "./App"
import "./index.css"

// Animation features load after first paint; components render their initial state until then.
const loadMotion = () => import("@/lib/motionFeatures").then((m) => m.default)

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
      // Don't hammer the server for things that won't change (404s, validation errors).
      retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
    },
  },
})

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <LazyMotion features={loadMotion}>
        <MotionConfig reducedMotion="user">
          <QueryClientProvider client={queryClient}>
            <BrowserRouter>
              <App />
            </BrowserRouter>
          </QueryClientProvider>
        </MotionConfig>
      </LazyMotion>
    </ThemeProvider>
  </StrictMode>,
)
