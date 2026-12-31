/* Small pieces every tab's list uses. */

import { useState, type ReactNode } from "react"
import { ExternalLinkIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { num } from "@/lib/format"

const PAGE = 50

/** How many rows to show. Starts over when `key` (the search, filters and order) changes, not when a row does. */
export function usePaging(key: string) {
  const [more, setMore] = useState({ key, limit: PAGE })
  const limit = more.key === key ? more.limit : PAGE
  return { limit, showMore: () => setMore({ key, limit: limit + PAGE }) }
}

export function ShowMore({ limit, total, showMore }: { limit: number; total: number; showMore: () => void }) {
  if (!total) return null
  return (
    <div className="flex items-center justify-center gap-4 pt-2 text-sm text-muted-foreground">
      <span>Showing {num(Math.min(limit, total))} of {num(total)}</span>
      {total > limit && <Button variant="outline" onClick={showMore}>Show more</Button>}
    </div>
  )
}

export function Corrections({ of }: { of: { typed: string; used: string[] }[] }) {
  return of.map((c) => (
    <p key={c.typed} role="status" className="text-sm text-muted-foreground">
      Nothing contains “{c.typed}”. Showing <b className="font-medium text-foreground">{c.used.join(", ")}</b> instead.
    </p>
  ))
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <div className="space-y-4 rounded-xl border border-dashed px-4 py-16 text-center text-muted-foreground"><p>{children}</p>{action}</div>
}

export function ViewToggle({ value, options, onChange }: { value: string; options: [string, string][]; onChange: (value: string) => void }) {
  return (
    <ToggleGroup aria-label="View" variant="outline" className="w-full sm:w-auto" value={[value]} onValueChange={([v]) => v && onChange(v)}>
      {options.map(([key, name]) => (
        <ToggleGroupItem key={key} value={key}
          className="h-10 flex-1 px-4 text-muted-foreground aria-pressed:border-primary aria-pressed:bg-secondary aria-pressed:text-primary">{name}</ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}

export const Out = ({ href, children }: { href: string; children: ReactNode }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline">
    {children}<ExternalLinkIcon className="size-3.5 shrink-0" />
  </a>
)
