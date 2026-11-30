import { useMutation, useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"
import { Square, Trash2 } from "@/components/icons"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"

type Props = { id: string; name: string; compact?: boolean; onDone?: () => void }

/** Takes a waiting build off the queue, or ends a running one after its current model call. */
export function StopBuildButton({ id, name, compact, onDone }: Props) {
  const qc = useQueryClient()
  const stop = useMutation({
    mutationFn: () => api.stop(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["runs"] })
      void qc.invalidateQueries({ queryKey: ["build", id] })
      onDone?.()
    },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Button
      variant="outline"
      size={compact ? "icon-sm" : "sm"}
      disabled={stop.isPending}
      aria-label={`Stop the build ${name}`}
      title="Stop build"
      onClick={() => window.confirm(`Stop "${name}"? A running build ends after its current model call and keeps a partial report.`) && stop.mutate()}
    >
      <Square weight="fill" /> {!compact && (stop.isPending ? "Stopping…" : "Stop build")}
    </Button>
  )
}

/** Deletes a finished run folder for good. The server refuses showcase and in-progress runs. */
export function DeleteRunButton({ id, name, compact, onDone }: Props) {
  const qc = useQueryClient()
  const del = useMutation({
    mutationFn: () => api.deleteRun(id),
    onSuccess: () => {
      toast.success(`Deleted ${name}`)
      void qc.invalidateQueries({ queryKey: ["runs"] })
      qc.removeQueries({ queryKey: ["run", id] })
      onDone?.()
    },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Button
      variant="ghost"
      size={compact ? "icon-sm" : "sm"}
      className="text-muted-foreground hover:text-fail"
      disabled={del.isPending}
      aria-label={`Delete the run ${name}`}
      title="Delete run"
      onClick={() => window.confirm(`Delete "${name}" and all its files? This can't be undone.`) && del.mutate()}
    >
      <Trash2 /> {!compact && "Delete"}
    </Button>
  )
}
