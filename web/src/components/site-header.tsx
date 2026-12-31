import { useLayoutEffect, useRef } from "react"
import { cn } from "cn"
import { num } from "@/lib/format"
import { BLANK, toQuery } from "@/lib/url-state"

const NAMES: [string, string][] = [["new", "New"], ["archive", "Archive"], ["picked", "Picked"], ["hiring", "Hiring"], ["funding", "Funding"], ["map", "Map"]]

export function SiteHeader({ tab, counts, onTab }: { tab: string; counts: Record<string, number | undefined>; onTab: (tab: string) => void }) {
  const row = useRef<HTMLElement>(null)
  useLayoutEffect(() => {   // on a narrow screen the row scrolls: keep the open tab in sight
    const nav = row.current!, a = nav.querySelector<HTMLElement>("[aria-current]")
    if (a) nav.scrollLeft = a.offsetLeft - nav.offsetLeft - (nav.clientWidth - a.offsetWidth) / 2
  }, [tab])
  return (
    <header className="mb-6">
      <h1 className="font-display text-4xl leading-none whitespace-nowrap text-primary uppercase sm:text-6xl">Scout · the watch</h1>
      <nav ref={row} aria-label="Tabs" className="mt-6 flex gap-1 overflow-x-auto border-b">
        {NAMES.map(([key, name]) => (
          // real links, so a tab can be opened in a window of its own
          <a key={key} href={location.pathname + toQuery({ ...BLANK, tab: key })} aria-current={key === tab ? "page" : undefined}
            onClick={(e) => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); onTab(key) }}
            className={cn("flex shrink-0 items-baseline gap-2 border-b-2 border-transparent px-2 py-3 font-medium text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 sm:px-4",
              key === tab && "border-primary text-foreground")}>
            {name}<span className="hidden min-w-[3ch] font-mono text-sm text-primary sm:inline">{counts[key] === undefined ? "" : num(counts[key])}</span>
          </a>
        ))}
      </nav>
    </header>
  )
}
