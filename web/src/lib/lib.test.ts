import { describe, expect, it } from "vitest"
import { withLast } from "./counts"
import { FILTER_COUNT, facetOptions, passes } from "./facets"
import { HIRING_KEYS, ROLE_SORTS, SEARCH_FIELDS, byCompany, facets, groupChanges, postedFits, postedName, sortRoles, toRoles, type ApiRole, type Backers, type Company, type HiringData } from "./hiring"
import { buildGraph, drawn, inWords, links, routes } from "./graph"
import { buildIndex, editDistance, highlightParts, search } from "./search"
import { fundingFacets, funderTotals, sortOrgs, type FundingData, type Org } from "./funding"
import { groupOf, onTab, researchFacets, sortItems, type Item, type Meta } from "./research"
import { compare, parseSort } from "./sort"
import { BLANK, parseState, startQuery, toQuery } from "./url-state"

const role = (title: string, more: Partial<ApiRole> = {}): ApiRole =>
  ({ title, location: "", department: "", url: "", posted: null, tags: "", kind: "Other", level: "Not stated", place: "Not stated", ...more })
const company = (name: string, roles: ApiRole[], more: Partial<Company> = {}): Company =>
  ({ name, type: "employer", link: null, source: "list", board_url: null, platform: "ashby", status: "resolved", reason: "", roles, ...more })

const data: HiringData = {
  run: { id: 1, at: "2026-12-27T23:56", attempted: 2, fetched: 2, failed: 0 },
  changes: [], open: { list: 3, feed: 1 },
  companies: [
    company("Acme", [
      role("Research Engineer", { posted: "2026-12-25", kind: "Research", place: "London", location: "London" }),
      role("Maintenance Lead", { posted: "2026-12-05", kind: "Engineering", place: "Zürich", location: "Zürich" }),
      role("Accountant", { kind: "Operations" }),
    ]),
    company("Research House", [role("AI Policy Fellow", { posted: "2026-10-01", kind: "Policy", place: "London" })], { source: "feed" }),
    company("Crux", [], { status: "unresolved", reason: "no_board_url" }),
  ],
}
const backers: Backers = {
  on_topic: 1,
  topics: [{ key: "safety", label: "AI safety" }],
  funders: [{ id: "ltff", name: "Long-Term Future Fund", kind: "philanthropy", url: null }],
  companies: { Acme: { site: null, description: null, topics: ["safety"], funders: ["ltff"], grants: [] } },
}
const FACETS = facets(backers)
const roles = toRoles(data)
const index = buildIndex(roles, SEARCH_FIELDS)
const find = (q: string) => sortRoles(search(index, q).hits, null).map((r) => r.title)
const facet = (key: string) => FACETS.find((f) => f.key === key)!

describe("search", () => {
  it("puts title matches before company matches, though the company's role could be newer", () =>
    expect(find("research")).toEqual(["Research Engineer", "AI Policy Fellow"]))
  it("needs every word, in any field and order", () => {
    expect(find("london engineer")).toEqual(["Research Engineer"])
    expect(find("london accountant")).toEqual([])
  })
  it("finds one or two letters only at the start of a word", () => expect(find("ai")).toEqual(["AI Policy Fellow"]))
  it("ignores accents and stray punctuation", () => expect(find("zurich,")).toEqual(["Maintenance Lead"]))
  it("forgives a typo and says what it used", () => {
    const r = search(index, "reserach enginer")
    expect(r.corrections).toEqual([{ typed: "reserach", used: ["research"] }, { typed: "enginer", used: ["engineer"] }])
    expect(r.hits.map((h) => h.row.title)).toEqual(["Research Engineer"])
  })
  it("does not guess when the word exists, or is nowhere near", () => {
    expect(search(index, "lead").corrections).toEqual([])
    expect(search(index, "xylophone").hits).toEqual([])
  })
  it("counts edits", () => {
    expect(editDistance("abcd", "abdc", 2)).toBe(1)
    expect(editDistance("kitten", "sitting", 3)).toBe(3)
    expect(editDistance("kitten", "sitting", 1)).toBe(2)
  })
  it("marks what matched, accents kept", () =>
    expect(highlightParts("In Zürich", [["zurich"]])).toEqual([{ text: "In ", hit: false }, { text: "Zürich", hit: true }]))
})

describe("filters", () => {
  it("counts a role from this week in the last 30 days too", () => {
    const fits = (v: string) => roles.filter((r) => postedFits(r, v)).length
    expect(["7", "30", "90", "undated"].map(fits)).toEqual([1, 2, 3, 1])
  })
  it("takes a stretch of dates, both ends included, either end open", () => {
    const fits = (v: string) => roles.filter((r) => passes(r, FACETS, { posted: [v] })).map((r) => r.title)
    expect(fits("2026-12-05..2026-12-24")).toEqual(["Maintenance Lead"])
    expect(fits("2026-12-05..")).toEqual(["Research Engineer", "Maintenance Lead"])
    expect(fits("..2026-10-01")).toEqual(["AI Policy Fellow"])
    expect(fits("nonsense")).toEqual([])
    expect([postedName("2026-12-05.."), postedName("nonsense"), postedName("7")]).toEqual(["since 5 Dec 2026", "nonsense", "Last 7 days"])
  })
  it("filters by topic and funder, and calls a company without a record not known", () => {
    const options = (key: string) => facetOptions(roles, FACETS, facet(key), {}).map((o) => [o.label, o.count])
    expect(options("topic")).toEqual([["AI safety", 3], ["Not known", 1]])
    expect(options("funder")).toEqual([["Long-Term Future Fund", 3], ["Not known", 1]])
  })
  it("takes any chosen value within a filter, and all filters together", () => {
    const left = (chosen: Record<string, string[]>) => roles.filter((r) => passes(r, FACETS, chosen)).length
    expect(left({ kind: ["Research", "Policy"] })).toBe(2)
    expect(left({ kind: ["Research", "Policy"], company: ["Acme"] })).toBe(1)
    expect(left({ kind: [] })).toBe(4)
  })
  it("counts choices given the other filters, and keeps a chosen one at 0", () =>
    expect(facetOptions(roles, FACETS, facet("kind"), { place: ["London"], kind: ["Operations"] }).map((o) => [o.value, o.count]))
      .toEqual([["Policy", 1], ["Research", 1], ["Operations", 0]]))
})

describe("order and address", () => {
  const all = search(index, "").hits
  it("sorts either way with undated roles last", () => {
    expect(sortRoles(all, parseSort("posted:asc", ROLE_SORTS)).at(-1)!.title).toBe("Accountant")
    expect(sortRoles(all, parseSort("posted:desc", ROLE_SORTS)).at(-1)!.title).toBe("Accountant")
    expect(sortRoles(all, parseSort("title:asc", ROLE_SORTS))[0].title).toBe("Accountant")
    expect(parseSort("nonsense:asc", ROLE_SORTS)).toBeNull()
  })
  it("survives a round trip through the address bar", () => {
    const s = { tab: "hiring", q: "a & b", view: "companies", sort: "title:asc", all: true, chosen: { place: ["Washington, DC", "Zürich"] } }
    expect(parseState(toQuery(s), HIRING_KEYS)).toEqual(s)
    expect(toQuery(parseState("", HIRING_KEYS))).toBe("")
    expect(parseState("?tab=nowhere", HIRING_KEYS)).toEqual(BLANK)
  })
})

describe("companies", () => {
  const names = (all: boolean, chosen = {}, terms: string[][] = []) =>
    byCompany(data, terms.length ? [] : roles.filter((r) => passes(r, FACETS, chosen)), { all, chosen, terms }).map((c) => c.company.name)
  it("lists those without roles only when asked, and never under a filter about roles", () => {
    expect(names(false)).toEqual(["Acme", "Research House"])
    expect(names(true)).toEqual(["Acme", "Research House", "Crux"])
    expect(names(true, { kind: ["Research"] })).toEqual(["Acme"])
    expect(names(true, { board: ["feed"] })).toEqual(["Research House"])
    expect(names(true, {}, [["crux"]])).toEqual(["Crux"])
  })
})

it("groups the last run's changes by company and counts repeated titles", () => {
  const appeared = (company: string, title: string) => ({ change: "appeared" as const, company, title })
  const g = groupChanges([appeared("A", "x"), appeared("B", "y"), appeared("B", "y"), { ...appeared("A", "z"), change: "closed" }], "appeared")
  expect(g).toEqual({ total: 3, companies: [
    { name: "B", total: 2, titles: [{ title: "y", times: 2 }] }, { name: "A", total: 1, titles: [{ title: "x", times: 1 }] }] })
})

describe("research", () => {
  const item = (title: string, more: Partial<Item> = {}): Item => ({
    item_id: title, url: null, title, summary: "", authors: "", published: null, first_seen: "2026-12-30T07:00", baseline: false, why: null, noted_on: null,
    source_id: "s", source: "S", saved_by_hand: false, followed_closely: false, field: "safety", matched: [], status: "waiting", tab: "new", pick: null, ...more })
  const picked = item("picked", { tab: null, pick: { picked_at: "2026-12-31T09:00", why: null, status: "started", folder: null } })
  const meta: Meta = { tabs: { new: 0, archive: 0, picked: 0 }, fields: [], sources: [], last_fetch: { at: null, ok: 0, failed: 0 }, writeups_dir: "", open_cards: [] }
  const order = (items: Item[], tab: "new" | "archive", searching = false) => sortItems(items.map((row, i) => ({ row, score: i })), tab, searching).map((i) => i.title)

  it("keeps a pick under Picked when its source is no longer followed", () => {
    expect([onTab(picked, "picked"), onTab(picked, "new"), onTab(item("a"), "picked")]).toEqual([true, false, false])
    expect(groupOf(picked, "picked")).toBe("Picked Thursday, 31 December 2026")
  })
  it("puts the newest first, by day found and then day published; the best match when searching", () => {
    const items = [item("old", { published: "2026-12-01" }), item("new", { published: "2026-12-29" }), item("yesterday", { first_seen: "2026-12-29T23:00", published: "2026-12-30" })]
    expect(order(items, "new")).toEqual(["new", "old", "yesterday"])
    expect(order(items, "archive")).toEqual(["yesterday", "new", "old"])
    expect(order(items, "new", true)).toEqual(["yesterday", "new", "old"])
  })
  it("offers note status only on New and progress only on Picked", () => {
    const keys = (t: "new" | "archive" | "picked") => researchFacets(t, meta).map((f) => f.key)
    for (const t of ["new", "archive", "picked"] as const) expect(FILTER_COUNT[t]).toBe(keys(t).length)
    expect([keys("new"), keys("archive"), keys("picked")]).toEqual([["field", "source", "note", "marked"], ["field", "source", "marked"], ["field", "source", "pick", "marked"]])
  })
})

describe("funding", () => {
  const org = (name: string, more: Partial<Org> = {}): Org => ({ key: name, name, site: null, url: null, kind: "nonprofit", description: null, described_by: null, on_map: false,
    ai: false, topics: [], terms: [], focus_from: [], funders: ["a"], grants: [], total_usd: null, latest_year: null, hiring: null, ...more })
  const funder = (id: string, kind: string) => ({ id, name: id, kind, url: null, reader: "x", note: null, focus: null, last_fetched_at: null, last_status: "ok", last_error: null, left_out: 0 })
  const orgs = [org("One", { topics: ["safety"], total_usd: 5 }), org("Two", { funders: ["a", "b"], ai: true }), org("Three", { total_usd: 50 })]
  const data: FundingData = { funders: [funder("a", "philanthropy"), funder("b", "venture")], topics: [{ key: "safety", label: "AI safety" }], orgs }
  const sorted = (key: string, desc: boolean) => sortOrgs(orgs.map((row) => ({ row, score: 0 })), { key, desc }).map((o) => o.name)

  it("sorts by money with unknown amounts last either way, and by most funders to begin with", () => {
    expect(sorted("money", true)).toEqual(["Three", "One", "Two"])
    expect(sorted("money", false)).toEqual(["One", "Three", "Two"])
    expect(sortOrgs(orgs.map((row) => ({ row, score: 0 })), null)[0].name).toBe("Two")
    expect(compare(9, 10, false)).toBeLessThan(0)
  })
  it("tells off-topic AI from not about AI, and counts an organisation under each kind of its funders", () => {
    const options = (key: string) => facetOptions(orgs, fundingFacets(data), fundingFacets(data).find((f) => f.key === key)!, {}).map((o) => [o.value, o.count])
    expect(FILTER_COUNT.funding).toBe(fundingFacets(data).length)
    expect(options("topic")).toEqual([["safety", 1], ["ai", 1], ["none", 1]])
    expect(options("fkind")).toEqual([["philanthropy", 3], ["venture", 1]])
    expect(funderTotals(data).get("a")).toEqual({ all: 3, onTopic: 1 })
  })
})

describe("while the page loads", () => {
  it("draws the placeholder with as many filters as Hiring has", () => expect(FILTER_COUNT.hiring).toBe(FACETS.length))
  it("shows the last counts until new ones arrive, and a new zero is a count", () => {
    expect(withLast({ new: 5, hiring: 900 }, { new: 0, hiring: undefined })).toEqual({ new: 0, hiring: 900 })
  })
})

describe("the map", () => {
  const known = (funders: string[], topics: string[] = []) => ({ site: null, description: null, topics, funders, grants: [] })
  const name = (id: string) => ({ id, name: id.toUpperCase(), kind: "venture", url: null })
  const graph = buildGraph(
    { ...data, companies: [company("Both", [role("a"), role("b")]), company("One", [role("a")]), company("Two", [role("a")]), company("Far", [role("a")]), company("Closed", []), company("Unknown", [role("a")])] },
    { topics: [{ key: "safety", label: "AI safety" }, { key: "unused", label: "Unused" }], funders: ["x", "y", "z", "idle"].map(name), on_topic: 0,
      companies: { Both: known(["x", "y"], ["safety"]), One: known(["x"], ["safety"]), Two: known(["y"]), Far: known(["z", "not-listed"]), Closed: known(["x"]) } })

  it("holds hiring companies with a known link, and only funders and topics that have one", () => {
    expect([...graph.keys()].sort()).toEqual(["c:Both", "c:Far", "c:One", "c:Two", "f:x", "f:y", "f:z", "t:safety"])
    expect(graph.get("c:Both")!.roles).toBe(2)
  })
  it("starts with shared companies and opens the rest one node at a time", () => {
    const companies = (asked: Partial<Parameters<typeof drawn>[1]>) => [...drawn(graph, { open: [], also: [], ...asked })].filter((id) => id.startsWith("c:")).sort()
    expect(companies({})).toEqual(["c:Both"])
    expect(companies({ open: ["f:x", "f:gone"] })).toEqual(["c:Both", "c:One"])
    expect(companies({ at: "c:Far", also: ["c:Two"] })).toEqual(["c:Both", "c:Far", "c:Two"])
    expect(links(graph, new Set(["c:Both", "f:x", "f:z"]))).toEqual([{ company: "c:Both", other: "f:x" }])
  })
  it("finds every shortest route, through funders first, and says when there is none", () => {
    expect(routes(graph, "c:One", "c:Both")).toEqual([["c:One", "f:x", "c:Both"], ["c:One", "t:safety", "c:Both"]])
    expect(routes(graph, "c:One", "c:Two").map((p) => p.length)).toEqual([5, 5])
    expect(routes(graph, "c:One", "c:Far")).toEqual([])
    expect(routes(graph, "c:One", "c:One")).toEqual([])
    expect(inWords(graph, ["c:One", "t:safety", "c:Both", "f:y"])).toBe("One works on AI safety, which is worked on by Both, which is funded by Y")
  })
})

it("opens the tab an old link names, unless the address says otherwise", () => {
  expect(startQuery("", "#hiring")).toBe("?tab=hiring")
  expect(startQuery("?tab=map", "#hiring")).toBe("?tab=map")
  expect(startQuery("", "#nonsense")).toBe("")
})
