import { useDeferredValue, useMemo } from "react"
import { FilterBar } from "@/components/filter-bar"
import { ItemActions } from "@/components/item-actions"
import { ItemCard } from "@/components/item-card"
import { Corrections, Empty, ShowMore, usePaging } from "@/components/list-parts"
import { Button } from "@/components/ui/button"
import { PUBLIC } from "@/lib/api"
import { passes } from "@/lib/facets"
import { count, day } from "@/lib/format"
import { RESEARCH, RESEARCH_FIELDS, groupOf, onTab, researchFacets, sortItems, type Item, type Meta, type ResearchTab as Tab } from "@/lib/research"
import { buildIndex, search } from "@/lib/search"
import type { PageState } from "@/lib/url-state"

export function ResearchTab({ tab, items, meta, state, update, onTab: go, onChanged }: {
  tab: Tab
  items: Item[]
  meta: Meta
  state: PageState
  update: (patch: Partial<PageState>) => void
  onTab: (tab: string, patch?: Partial<PageState>) => void
  onChanged: () => Promise<unknown>
}) {
  const { chosen } = state
  const q = useDeferredValue(state.q)
  const filters = useMemo(() => researchFacets(tab, meta), [tab, meta])
  // one index for all three tabs, so an empty search can say where its matches are
  const index = useMemo(() => buildIndex(items, RESEARCH_FIELDS), [items])
  const found = useMemo(() => search(index, q), [index, q])
  const here = useMemo(() => found.hits.filter((h) => onTab(h.row, tab)), [found, tab])
  const shown = useMemo(() => sortItems(here.filter((h) => passes(h.row, filters, chosen)), tab, !!q.trim()), [here, filters, chosen, tab, q])
  const { limit, showMore } = usePaging(JSON.stringify([q, chosen]))

  const narrowed = !!q.trim() || filters.some((f) => chosen[f.key]?.length)
  const elsewhere = shown.length || !narrowed ? [] : (Object.keys(RESEARCH) as Tab[])
    .map((t) => ({ t, n: t === tab ? 0 : found.hits.filter((h) => onTab(h.row, t) && passes(h.row, filters, chosen)).length })).filter((x) => x.n)

  const names = new Map(meta.fields.map((f) => [f.key, f.label]))
  const groups: { title: string; items: Item[] }[] = []
  for (const i of shown.slice(0, limit)) {
    const title = q.trim() ? "" : groupOf(i, tab)
    if (groups.at(-1)?.title === title) groups.at(-1)!.items.push(i)
    else groups.push({ title, items: [i] })
  }
  const fetched = meta.last_fetch

  return (
    <main className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {fetched.at ? `Updated ${day(fetched.at)} at ${fetched.at.slice(11, 16)} from ${count(meta.sources.length, "source")}` : "Nothing fetched yet"}
        {fetched.failed > 0 && <span className="text-destructive"> · {fetched.failed} failed</span>}
        {meta.open_cards.length > 0 && <> · Open card: <button type="button" onClick={() => go("picked", { chosen: { pick: ["started"] } })} className="cursor-pointer text-pick underline-offset-4 hover:underline">{meta.open_cards.map((f) => f.split("/").pop()).join(", ")}</button></>}
      </p>
      <FilterBar placeholder="Search titles, summaries, authors and sources" q={state.q} onSearch={(next) => update({ q: next })}
        rows={here.map((h) => h.row)} facets={filters} chosen={chosen} onChoose={(next) => update({ chosen: next })}
        onClear={() => update({ q: "", chosen: {} })} summary={count(shown.length, "item")} />
      <Corrections of={found.corrections} />

      {!shown.length && (narrowed ? (
        <Empty action={
          <div className="flex flex-wrap justify-center gap-2">
            {elsewhere.map(({ t, n }) => <Button key={t} onClick={() => go(t, { q: state.q, chosen })}>Show {count(n, "match", "matches")} in {RESEARCH[t]}</Button>)}
            <Button variant="outline" onClick={() => update({ q: "", chosen: {} })}>Clear all</Button>
          </div>
        }>Nothing in {RESEARCH[tab]} matches this search and these filters.</Empty>
      ) : <Empty>{tab === "picked" ? `Nothing picked yet.${PUBLIC ? "" : " Pick an item from New or Archive and it shows up here."}` : "Nothing here yet."}</Empty>)}

      {groups.map((g) => (
        <section key={g.title} className="space-y-2">
          {g.title && <h2 className="pt-4 text-sm font-medium text-primary">{g.title}</h2>}
          <ul className="divide-y overflow-hidden rounded-xl border">
            {g.items.map((i) => (
              <ItemCard key={i.item_id} item={i} field={names.get(i.field) ?? i.field} terms={found.terms}>
                <ItemActions item={i} meta={meta} inPicked={tab === "picked"} onChanged={onChanged} onSeePicked={() => go("picked")} />
              </ItemCard>
            ))}
          </ul>
        </section>
      ))}
      <ShowMore limit={limit} total={shown.length} showMore={showMore} />
    </main>
  )
}
