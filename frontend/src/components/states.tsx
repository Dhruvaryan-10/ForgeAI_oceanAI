import { AlertOctagon, type AppIcon } from "@/components/icons"
import type { ReactNode } from "react"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

export function EmptyState({ icon: Icon, title, children, action, className }: {
  icon: AppIcon
  title: string
  children?: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex flex-col items-start gap-3 rounded-2xl border border-dashed p-8", className)}>
      <Icon className="size-5 text-muted-foreground" aria-hidden />
      <div>
        <p className="font-medium">{title}</p>
        {children && <div className="mt-1 max-w-prose text-sm text-muted-foreground">{children}</div>}
      </div>
      {action}
    </div>
  )
}

export function ErrorState({ title = "Couldn't load this", error, action, className }: {
  title?: string
  error: unknown
  action?: ReactNode
  className?: string
}) {
  const message = error instanceof Error ? error.message : String(error)
  return (
    <div role="alert" className={cn("flex items-start gap-3 rounded-2xl border border-fail/30 bg-fail/5 p-5", className)}>
      <AlertOctagon className="mt-0.5 size-5 shrink-0 text-fail" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{title}</p>
        <p className="mt-1 break-words text-sm text-muted-foreground">{message}</p>
        {action && <div className="mt-3">{action}</div>}
      </div>
    </div>
  )
}

export function CardsSkeleton({ count = 3 }: { count?: number }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }, (_, i) => (
        <Skeleton key={i} className="h-40 rounded-2xl" />
      ))}
    </div>
  )
}

export function PageSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-9 w-72" />
      <Skeleton className="h-4 w-96 max-w-full" />
      <Skeleton className="h-10 w-full max-w-2xl rounded-xl" />
      <div className="grid gap-4 md:grid-cols-3">
        <Skeleton className="h-32 rounded-2xl" />
        <Skeleton className="h-32 rounded-2xl" />
        <Skeleton className="h-32 rounded-2xl" />
      </div>
      <Skeleton className="h-64 rounded-2xl" />
    </div>
  )
}
