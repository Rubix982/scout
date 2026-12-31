import { useDeferredValue, useMemo, useState } from "react"
import { InfoIcon } from "lucide-react"
import { FilterBar } from "@/components/filter-bar"
import { Highlight } from "@/components/highlight"
import { Corrections, Empty, Out, ShowMore, ViewToggle, usePaging } from "@/components/list-parts"
import { OrgPanel } from "@/components/org-panel"
import { SortTable, type Column } from "@/components/sort-table"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { passes } from "@/lib/facets"
import { count, money, num, safeUrl } from "@/lib/format"
import { FUNDER_KINDS, ORG_SORTS, funderStatus, funderTotals, fundingFacets, fundingFields, sortOrgs, wasRead, type Funder, type FundingData, type Org } from "@/lib/funding"
import { buildIndex, search } from "@/lib/search"
import { compare, parseSort, sortText } from "@/lib/sort"
import type { PageState } from "@/lib/url-state"

const link = "cursor-pointer text-left text-primary underline-offset-4 hover:underline"

export function FundingTab({ data, state, update, onRoles, mapped, onMap }: {
  data: FundingData
  state: PageState
  update: (patch: Partial<PageState>) => void
  onRoles: (company: string) => void
  /** whether the map has this organisation: it joins the two more strictly than this tab does */
  mapped: (org: Org) => boolean
  onMap: (company: string) => void
}) {
  const { chosen } = state
  const fundersView = state.view === "funders"
  const q = useDeferredValue(state.q)
  const sort = parseSort(state.sort, Object.keys(ORG_SORTS))
  const [panel, setPanel] = useState<Org | null>(null)
  const filters = useMemo(() => fundingFacets(data), [data])
  const topics = new Map(data.topics.map((t) => [t.key, t.label])), names = new Map(data.funders.map((f) => [f.id, f.name]))
  // asking for organisations off my topics by name shows them, ticked or not
  const all = state.all || !!chosen.topic?.some((t) => !topics.has(t))

  const index = useMemo(() => buildIndex(data.orgs, fundingFields(data)), [data])
  const found = useMemo(() => search(index, q), [index, q])
  const hits = useMemo(() => found.hits.filter((h) => all || h.row.topics.length), [found, all])
  const orgs = useMemo(() => sortOrgs(hits.filter((h) => passes(h.row, filters, chosen)), parseSort(state.sort, Object.keys(ORG_SORTS))), [hits, filters, chosen, state.sort])
  const { limit, showMore } = usePaging(JSON.stringify([q, chosen, state.sort, all]))
  const offTopic = useMemo(() => (all ? 0 : found.hits.filter((h) => !h.row.topics.length && passes(h.row, filters, chosen)).length), [found, all, filters, chosen])
  const unread = data.funders.filter((f) => !wasRead(f))

  const toggle = <ViewToggle value={fundersView ? "funders" : "orgs"} options={[["orgs", "Organisations"], ["funders", "Funders"]]}
    onChange={(v) => update({ view: v === "orgs" ? "" : v, sort: "" })} />
  const orgName = (o: Org) => <button type="button" aria-haspopup="dialog" onClick={() => setPanel(o)} className="cursor-pointer text-left font-medium underline-offset-4 hover:underline"><Highlight text={o.name} terms={found.terms} /></button>
  const roles = (o: Org) => o.hiring && <button type="button" onClick={() => onRoles(o.hiring!.company)} className={link}>{count(o.hiring.open, "role")}</button>
  const columns: Column<Org>[] = [
    { key: "name", label: "Organisation", className: "md:w-[38%]", cell: (o) => (
      <>
        {orgName(o)}
        {o.description && <p className="mt-1 line-clamp-2 text-muted-foreground"><Highlight text={o.description} terms={found.terms} /></p>}
        <p className="mt-1 text-muted-foreground md:hidden">{o.funders.map((f) => names.get(f)).join(", ")}{o.hiring && <> · {roles(o)}</>}</p>
      </>
    ) },
    { key: "topics", label: "Works on", first: "none", className: "hidden md:table-cell md:w-[17%]", cell: (o) => (
      <div className="flex flex-wrap gap-1.5">{o.topics.length ? o.topics.map((t) => <Badge key={t} variant="outline" className="h-auto whitespace-normal">{topics.get(t)}</Badge>) : <span className="text-muted-foreground">{o.ai ? "AI, none of my topics" : "Not known"}</span>}</div>
    ) },
    { key: "funders", label: "Funded by", first: "desc", className: "hidden md:table-cell md:w-[19%]", cell: (o) => (
      <div className="flex flex-col items-start gap-0.5">
        {o.funders.slice(0, 3).map((f) => <button key={f} type="button" title={`Everything ${names.get(f)} funds`} onClick={() => update({ chosen: { funder: [f] }, q: "" })} className={link}>{names.get(f)}</button>)}
        {o.funders.length > 3 && <button type="button" onClick={() => setPanel(o)} className="cursor-pointer text-muted-foreground hover:text-foreground">and {o.funders.length - 3} more</button>}
      </div>
    ) },
    { key: "money", label: "Money", first: "desc", title: "The grants whose amount is published, added up", className: "w-24", cell: (o) => <span className="font-mono text-xs">{o.total_usd ? money(o.total_usd) : ""}</span> },
    { key: "year", label: "Latest", first: "desc", className: "hidden w-24 md:table-cell", cell: (o) => <span className="font-mono text-xs text-muted-foreground">{o.latest_year}</span> },
    { key: "hiring", label: "Hiring", first: "desc", className: "hidden w-24 md:table-cell", cell: roles },
  ]

  return (
    <main className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
        <span>{data.funders.length - unread.length} of {data.funders.length} funders read · {num(data.orgs.length)} organisations found</span>
        <Popover>
          <PopoverTrigger render={<Button variant="outline" size="sm" />}><InfoIcon /> How to read this</PopoverTrigger>
          <PopoverContent align="start" className="w-96 max-w-[calc(100vw-2rem)] gap-3 p-4 leading-relaxed">
            <p><b>Topics</b> come from the watch's topic words, matched against what an organisation does and what its grants are for. Being on the AI safety field map counts as AI safety.</p>
            <p><b>Money</b> comes from grant lists only. Venture firms publish neither amounts nor years, so a firm here means only that it lists the company.</p>
            <p><b>Left out:</b> grants to people{unread.length > 0 && `, and funders not read: ${unread.map((f) => f.name).join(", ")}`}.</p>
          </PopoverContent>
        </Popover>
      </div>

      {fundersView ? (
        <>
          <div className="flex justify-end">{toggle}</div>
          <FundersTable data={data} sortBy={state.sort} onSort={(s) => update({ sort: s })}
            onFunder={(id) => update({ ...{ view: "", sort: "", q: "", all: true }, chosen: { funder: [id] } })} />
        </>
      ) : (
        <>
          <FilterBar placeholder="Search organisations, what they do and who funds them" q={state.q} onSearch={(next) => update({ q: next })}
            rows={hits.map((h) => h.row)} facets={filters} chosen={chosen} onChoose={(next) => update({ chosen: next })}
            onClear={() => update({ q: "", chosen: {} })} summary={count(orgs.length, "organisation")}>{toggle}</FilterBar>
          <label className="flex w-fit cursor-pointer items-center gap-2 text-sm text-muted-foreground">
            <Checkbox checked={all} onCheckedChange={(on) => update({ all: on, ...(!on && { chosen: { ...chosen, topic: (chosen.topic ?? []).filter((t) => topics.has(t)) } }) })} />
            Include organisations outside my topics{offTopic > 0 && ` (${num(offTopic)})`}
          </label>
          <Corrections of={found.corrections} />
          {orgs.length ? (
            <SortTable rows={orgs.slice(0, limit)} columns={columns} rowKey={(o) => o.key}
              sort={sort ?? (q.trim() ? null : { key: "funders", desc: true })} onSort={(s) => update({ sort: sortText(s) })} />
          ) : (
            <Empty action={
              <div className="flex flex-wrap justify-center gap-2">
                {offTopic > 0 && <Button onClick={() => update({ all: true })}>Show {num(offTopic)} outside my topics</Button>}
                <Button variant="outline" onClick={() => update({ q: "", chosen: {} })}>Clear all</Button>
              </div>
            }>No organisation matches this search and these filters.</Empty>
          )}
          <ShowMore limit={limit} total={orgs.length} showMore={showMore} />
        </>
      )}
      <OrgPanel org={panel} data={data} onClose={() => setPanel(null)} onRoles={onRoles} onMap={panel && mapped(panel) ? onMap : undefined} />
    </main>
  )
}

function FundersTable({ data, sortBy, onSort, onFunder }: { data: FundingData; sortBy: string; onSort: (sort: string) => void; onFunder: (id: string) => void }) {
  const totals = useMemo(() => funderTotals(data), [data])
  const value: Record<string, (f: Funder) => string | number> = {
    name: (f) => f.name, kind: (f) => FUNDER_KINDS[f.kind], all: (f) => totals.get(f.id)!.all, topical: (f) => totals.get(f.id)!.onTopic,
  }
  const sort = parseSort(sortBy, Object.keys(value)) ?? { key: "topical", desc: true }
  const rows = [...data.funders].sort((a, b) => compare(value[sort.key](a), value[sort.key](b), sort.desc) || a.name.localeCompare(b.name))
  const columns: Column<Funder>[] = [
    { key: "name", label: "Funder", className: "md:w-[28%]", cell: (f) => (safeUrl(f.url) ? <Out href={safeUrl(f.url)!}>{f.name}</Out> : f.name) },
    { key: "kind", label: "Kind", className: "hidden md:table-cell md:w-[14%]", cell: (f) => FUNDER_KINDS[f.kind] },
    { key: "all", label: "Funds", first: "desc", title: "Organisations it funds", className: "w-20 md:w-28", cell: (f) => (totals.get(f.id)!.all ? <button type="button" onClick={() => onFunder(f.id)} className={link}>{num(totals.get(f.id)!.all)}</button> : "0") },
    { key: "topical", label: "On topic", first: "desc", title: "Of those, organisations on my topics", className: "w-24 md:w-32", cell: (f) => num(totals.get(f.id)!.onTopic) },
    { key: "read", label: "Last read", first: "none", className: "hidden md:table-cell", cell: (f) => <span className={wasRead(f) ? "text-muted-foreground" : "text-destructive"}>{funderStatus(f)}</span> },
  ]
  return <SortTable rows={rows} columns={columns} rowKey={(f) => f.id} sort={sort} onSort={(s) => onSort(sortText(s))} />
}
