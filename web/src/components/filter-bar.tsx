import { Fragment, useEffect, useRef, type CSSProperties, type ReactNode } from "react"
import { SearchIcon, XIcon } from "lucide-react"
import { FacetFilter } from "@/components/facet-filter"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group"
import { facetName, facetOptions, toggle, type Facet, type Selections } from "@/lib/facets"

/** Search, filters and what is in use, for any list. `rows` are the ones the search found. */
export function FilterBar<T>({ placeholder, q, onSearch, rows, facets, chosen, onChoose, onClear, summary, controls = {}, children }: {
  placeholder: string
  q: string
  onSearch: (q: string) => void
  rows: T[]
  facets: Facet<T>[]
  chosen: Selections
  onChoose: (chosen: Selections) => void
  onClear: () => void
  summary: ReactNode
  /** a control of its own for a filter that is not a plain list of choices, by filter key */
  controls?: Record<string, (chosen: string[], onChange: (values: string[]) => void) => ReactNode>
  children?: ReactNode
}) {
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const slash = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || (e.target as HTMLElement).closest("input, textarea, [role=dialog]")) return
      e.preventDefault()
      input.current?.focus()
    }
    addEventListener("keydown", slash)
    return () => removeEventListener("keydown", slash)
  }, [])

  const set = (key: string, values: string[]) => onChoose({ ...chosen, [key]: values })
  const active = facets.flatMap((f) => (chosen[f.key] ?? []).map((value) => ({ f, value })))

  return (
    <section aria-label="Search and filters" className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-col gap-3 sm:flex-row">
        <InputGroup className="h-10 flex-1">
          <InputGroupInput ref={input} type="text" value={q} onChange={(e) => onSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && onSearch("")} placeholder={placeholder} aria-label={placeholder} />
          <InputGroupAddon><SearchIcon /></InputGroupAddon>
          <InputGroupAddon align="inline-end">
            {q ? <Button variant="ghost" size="icon-xs" aria-label="Clear the search" onClick={() => { onSearch(""); input.current?.focus() }}><XIcon /></Button>
              : <kbd className="hidden rounded border px-1.5 font-mono text-xs sm:inline">/</kbd>}
          </InputGroupAddon>
        </InputGroup>
        {children}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-[repeat(var(--columns),minmax(0,1fr))]" style={{ "--columns": facets.length > 6 ? Math.ceil(facets.length / 2) : facets.length } as CSSProperties}>
        {facets.map((f) => (
          <Fragment key={f.key}>
            {controls[f.key]?.(chosen[f.key] ?? [], (v) => set(f.key, v)) ?? (
              <FacetFilter label={f.label} options={facetOptions(rows, facets, f, chosen)} chosen={chosen[f.key]} onChange={(v) => set(f.key, v)} />
            )}
          </Fragment>
        ))}
      </div>
      <div className="flex min-h-7 flex-wrap items-center gap-2">
        <span role="status" className="mr-2 font-mono text-sm text-muted-foreground">{summary}</span>
        {active.map(({ f, value }) => (
          <Badge key={f.key + value} variant="secondary" className="h-6 max-w-full pr-0.5">
            <span className="truncate"><span className="text-muted-foreground">{f.label}:</span> {facetName(f, value)}</span>
            <button type="button" aria-label={`Remove ${f.label}: ${facetName(f, value)}`} onClick={() => set(f.key, toggle(chosen[f.key], value))}
              className="cursor-pointer rounded-full p-1 hover:bg-background focus-visible:outline-2"><XIcon className="size-3" /></button>
          </Badge>
        ))}
        {(active.length > 0 || q) && <Button variant="link" size="sm" onClick={onClear}>Clear all</Button>}
      </div>
    </section>
  )
}
