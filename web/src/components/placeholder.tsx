import type { CSSProperties } from "react"
import { Skeleton } from "@/components/ui/skeleton"
import { FILTER_COUNT } from "@/lib/facets"

/** A tab before its data: the same status line, search and filter box, and list, in the same places. */
export function Placeholder({ tab, note }: { tab: string; note: string }) {
  const n = FILTER_COUNT[tab] ?? 4
  return (
    <div className="space-y-4" aria-busy="true">
      <p role="status" className={["hiring", "funding", "map"].includes(tab) ? "flex min-h-7 items-center text-sm text-muted-foreground" : "text-sm text-muted-foreground"}>{note}</p>
      <div data-box className="space-y-3 rounded-xl border bg-card p-4">
        <Skeleton className="h-10" />
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-[repeat(var(--columns),minmax(0,1fr))]" style={{ "--columns": n > 6 ? Math.ceil(n / 2) : n } as CSSProperties}>
          {Array.from({ length: n }, (_, i) => <Skeleton key={i} className="h-9" />)}
        </div>
        <div className="h-7" />
      </div>
      <div className="h-[60vh] rounded-xl border" />
    </div>
  )
}
