import { useDeferredValue, useMemo, useState } from "react"
import { CompaniesList } from "@/components/companies-list"
import { CompanyPanel } from "@/components/company-panel"
import { FilterBar } from "@/components/filter-bar"
import { LastRun } from "@/components/last-run"
import { Corrections, Empty, ShowMore, ViewToggle, usePaging } from "@/components/list-parts"
import { PostedFilter } from "@/components/posted-filter"
import { RolesTable } from "@/components/roles-table"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Skeleton } from "@/components/ui/skeleton"
import { passes } from "@/lib/facets"
import { count } from "@/lib/format"
import { ROLE_SORTS, SEARCH_FIELDS, byCompany, facets, lastDay, sortRoles, toRoles, type Backers, type HiringData } from "@/lib/hiring"
import { buildIndex, search } from "@/lib/search"
import { parseSort, sortText } from "@/lib/sort"
import type { PageState } from "@/lib/url-state"

export function HiringTab({ data, backers, problem, state, update, onMap }: {
  data: HiringData
  backers: Backers | null
  /** why there is no funding data, when there is none */
  problem: string
  state: PageState
  update: (patch: Partial<PageState>) => void
  onMap: (company: string) => void
}) {
  const { chosen, all } = state
  const companiesView = state.view === "companies"
  const q = useDeferredValue(state.q)
  const sort = parseSort(state.sort, ROLE_SORTS)
  const [panel, setPanel] = useState<string | null>(null)
  const filters = useMemo(() => facets(backers), [backers])
  // a bookmarked funding filter waits for the funding data rather than saying nothing matches
  const waiting = !backers && !problem && !!(chosen.topic?.length || chosen.funder?.length)

  const index = useMemo(() => buildIndex(toRoles(data), SEARCH_FIELDS), [data])
  const found = useMemo(() => search(index, q), [index, q])
  const rows = useMemo(() => found.hits.map((h) => h.row), [found])
  const roles = useMemo(
    () => sortRoles(found.hits.filter((h) => passes(h.row, filters, chosen)), parseSort(state.sort, ROLE_SORTS)),
    [found, filters, chosen, state.sort])
  const companies = useMemo(() => byCompany(data, roles, { all, chosen, terms: found.terms }), [data, roles, all, chosen, found])
  const { limit, showMore } = usePaging(JSON.stringify([q, chosen, state.sort, state.view, all]))
  const total = companiesView ? companies.length : roles.length
  const clear = () => update({ q: "", chosen: {} })

  return (
    <main className="space-y-4">
      <LastRun data={data} />
      <FilterBar
        placeholder="Search roles, companies and places"
        q={state.q} onSearch={(next) => update({ q: next })}
        rows={rows} facets={filters} chosen={chosen} onChoose={(next) => update({ chosen: next })} onClear={clear}
        controls={{
          posted: (value, onChange) => (
            <PostedFilter roles={rows.filter((r) => passes(r, filters, chosen, "posted"))} last={lastDay(data)} chosen={value} onChange={onChange} />
          ),
        }}
        summary={waiting ? "Reading who funds what…" : companiesView
          ? `${count(companies.length, "company", "companies")} · ${count(roles.length, "role")}`
          : `${count(roles.length, "role")} at ${count(new Set(roles.map((r) => r.company)).size, "company", "companies")}`}
      >
        <ViewToggle value={companiesView ? "companies" : "roles"} options={[["roles", "Roles"], ["companies", "Companies"]]}
          onChange={(v) => update({ view: v === "roles" ? "" : v })} />
      </FilterBar>

      <Corrections of={found.corrections} />
      {companiesView && (
        <label className="flex w-fit cursor-pointer items-center gap-2 text-sm text-muted-foreground">
          <Checkbox checked={all} onCheckedChange={(on) => update({ all: on })} /> Include companies with no open roles
        </label>
      )}
      {problem && <p role="status" className="text-sm text-destructive">Who funds what could not be read. {problem} The other filters still work.</p>}

      {waiting ? <Skeleton className="h-96" /> : total === 0 ? (
        <Empty action={<Button variant="outline" onClick={clear}>Clear all</Button>}>No {companiesView ? "company" : "role"} matches this search and these filters.</Empty>
      ) : companiesView ? (
        <CompaniesList key={chosen.company?.join("|")} companies={companies.slice(0, limit)} terms={found.terms} open={!!chosen.company?.length} onCompany={setPanel} />
      ) : (
        <RolesTable roles={roles.slice(0, limit)} terms={found.terms}
          sort={sort ?? (q.trim() ? null : { key: "posted", desc: true })}
          onSort={(next) => update({ sort: sortText(next) })} onCompany={setPanel} />
      )}
      {!waiting && <ShowMore limit={limit} total={total} showMore={showMore} />}
      <CompanyPanel company={data.companies.find((c) => c.name === panel) ?? null} backers={backers} problem={problem}
        onClose={() => setPanel(null)}
        action={(name) => <Button variant="outline" size="lg" onClick={() => onMap(name)}>Show on the map</Button>}
        onOnly={(name) => { setPanel(null); update({ q: "", chosen: { company: [name] } }) }} />
    </main>
  )
}
