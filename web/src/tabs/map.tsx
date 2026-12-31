import { useDeferredValue, useMemo, useState } from "react"
import { WaypointsIcon, XIcon } from "lucide-react"
import { CompanyPanel } from "@/components/company-panel"
import { FilterBar } from "@/components/filter-bar"
import { Corrections } from "@/components/list-parts"
import { Network, Shape } from "@/components/network"
import { NodePicker } from "@/components/node-picker"
import { PostedFilter } from "@/components/posted-filter"
import { Button } from "@/components/ui/button"
import { passes } from "@/lib/facets"
import { count } from "@/lib/format"
import { MAP_KEYS, buildGraph, companyId, drawn, inWords, links, routes, type GraphNode, type NodeKind } from "@/lib/graph"
import { SEARCH_FIELDS, facets, lastDay, toRoles, type Backers, type HiringData } from "@/lib/hiring"
import { buildIndex, search } from "@/lib/search"
import type { PageState } from "@/lib/url-state"

const KEY: [NodeKind, string, string][] = [["funder", "Funder", "text-funder"], ["company", "Company, larger with more open roles", "text-primary"], ["topic", "Topic", "text-topic"]]
const ROUTES_SHOWN = 4

export function MapTab({ data, backers, state, update, onRoles }: {
  data: HiringData
  backers: Backers
  state: PageState
  update: (patch: Partial<PageState>) => void
  onRoles: (company: string) => void
}) {
  const { chosen } = state
  const q = useDeferredValue(state.q)
  const [panel, setPanel] = useState<string | null>(null)
  const graph = useMemo(() => buildGraph(data, backers), [data, backers])
  const filters = useMemo(() => facets(backers), [backers])
  const [at] = chosen.at ?? [], [from] = chosen.from ?? [], [to] = chosen.to ?? []
  const open = useMemo(() => (chosen.open ?? []).filter((id) => graph.has(id)), [chosen.open, graph])

  const paths = useMemo(() => (from && to ? routes(graph, from, to) : []), [graph, from, to])
  const onRoute = useMemo(() => new Set(paths.flat()), [paths])
  const lit = onRoute.size ? onRoute : at && graph.has(at) ? new Set([at, ...graph.get(at)!.near]) : null

  // the same roles, search and filters as the Hiring tab; a company fits when one of its roles does
  const index = useMemo(() => buildIndex(toRoles(data).filter((r) => graph.has(companyId(r.company))), SEARCH_FIELDS), [data, graph])
  const found = useMemo(() => search(index, q), [index, q])
  const rows = useMemo(() => found.hits.map((h) => h.row), [found])
  const narrowed = !!q.trim() || filters.some((f) => chosen[f.key]?.length)
  const roles = useMemo(() => rows.filter((r) => passes(r, filters, chosen)), [rows, filters, chosen])
  const fits = useMemo(() => new Set(roles.map((r) => companyId(r.company))), [roles])
  const all = !!chosen.matches?.length   // every company that fits the search and filters
  const ids = useMemo(() => drawn(graph, { open, at, also: [from, to, ...onRoute, ...(all ? fits : [])].filter(Boolean) }), [graph, open, at, from, to, onRoute, all, fits])
  const lines = useMemo(() => links(graph, ids), [graph, ids])
  const dim = (id: string) => narrowed && !(id.startsWith("c:") ? fits.has(id) : graph.get(id)!.near.some((c) => fits.has(c)))
  const undrawn = [...fits].filter((id) => !ids.has(id))

  const set = (patch: Record<string, string[]>) => update({ chosen: { ...chosen, ...patch } })
  const onNode = (n: GraphNode) => {
    if (n.kind === "company") { set({ at: [n.id] }); setPanel(n.name); return }
    const closing = open.includes(n.id)
    set({ open: closing ? open.filter((id) => id !== n.id) : [...open, n.id], at: closing ? [] : [n.id] })
  }
  const kept = Object.fromEntries(MAP_KEYS.map((k) => [k, chosen[k] ?? []]))
  const hiring = data.companies.filter((c) => c.roles.length).length
  const mapped = [...graph.values()].filter((n) => n.kind === "company").length

  return (
    <main className="space-y-4">
      <div className="flex min-h-7 flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted-foreground">
        {KEY.map(([kind, text, colour]) => (
          <span key={kind} className="flex items-center gap-2"><svg aria-hidden="true" viewBox="-10 -10 20 20" className={`size-4 ${colour}`}><Shape kind={kind} r={7} className="fill-current" /></svg>{text}</span>
        ))}
        <span>Click a funder or topic to show its companies. A number says how many are not drawn yet.</span>
      </div>
      <FilterBar placeholder="Search roles, companies and places" q={state.q} onSearch={(next) => update({ q: next })}
        rows={rows} facets={filters} chosen={chosen} onChoose={(next) => update({ chosen: next })} onClear={() => update({ q: "", chosen: kept })}
        controls={{ posted: (value, onChange) => <PostedFilter roles={rows.filter((r) => passes(r, filters, chosen, "posted"))} last={lastDay(data)} chosen={value} onChange={onChange} /> }}
        summary={`${count(fits.size, "company", "companies")} · ${count(roles.length, "role")}`} />
      <Corrections of={found.corrections} />

      <section aria-label="How two are connected" className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <WaypointsIcon className="size-4 text-muted-foreground" aria-hidden="true" />
          <span className="text-sm text-muted-foreground">How is</span>
          <NodePicker label="Choose one" graph={graph} value={from} onChange={(id) => set({ from: [id], at: [] })} />
          <span className="text-sm text-muted-foreground">connected to</span>
          <NodePicker label="Choose another" graph={graph} value={to} onChange={(id) => set({ to: [id], at: [] })} />
          {(from || to) && <Button variant="ghost" size="icon" aria-label="Clear the route" onClick={() => set({ from: [], to: [] })}><XIcon /></Button>}
          <span className="ml-auto flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            {undrawn.length > 0 && <Button variant="outline" onClick={() => set({ matches: ["1"], at: [] })}>{narrowed ? `Show ${count(undrawn.length, "more match", "more matches")}` : `Show all ${mapped} companies`}</Button>}
            {(open.length > 0 || all) && <Button variant="outline" onClick={() => set({ open: [], at: [], matches: [] })}>Fold all</Button>}
          </span>
        </div>
        {from && to && (
          <ul role="status" className="space-y-1 text-sm">
            {paths.slice(0, ROUTES_SHOWN).map((p) => <li key={p.join("|")}>{inWords(graph, p)}.</li>)}
            {paths.length > ROUTES_SHOWN && <li className="text-muted-foreground">And {count(paths.length - ROUTES_SHOWN, "more route")} as short, all lit on the map.</li>}
            {!paths.length && <li className="text-muted-foreground">{from === to ? "Choose two different ones." : "Nothing on the map connects these two."}</li>}
          </ul>
        )}
      </section>

      <Network graph={graph} ids={ids} links={lines} open={open} at={at} lit={lit} dim={dim} onNode={onNode} onClear={() => at && set({ at: [] })} />
      <p className="text-sm text-muted-foreground">
        {count(hiring - mapped, "more company", "more companies")} with open roles {hiring - mapped === 1 ? "is" : "are"} not on the map: none of the funders Scout reads lists them. They may still have funders.
      </p>
      <CompanyPanel company={data.companies.find((c) => c.name === panel) ?? null} backers={backers} problem="" onClose={() => setPanel(null)}
        onOnly={onRoles} action={(name) => <Button variant="outline" size="lg" onClick={() => { setPanel(null); set({ from: [companyId(name)], to: [], at: [companyId(name)] }) }}>Connect it to another</Button>} />
    </main>
  )
}
