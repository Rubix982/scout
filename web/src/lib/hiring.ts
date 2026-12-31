/* What the Hiring tab knows: the shape of /api/hiring, its filters, and its orderings. */

import type { Facet, Selections } from "./facets"
import { day } from "./format"
import type { FunderName, Grant } from "./funding"
import { matchesTerms, type Field } from "./search"
import { compare, type Sort } from "./sort"

export interface ApiRole {
  title: string
  location: string
  department: string
  url: string
  posted: string | null
  tags: string
  kind: string
  level: string
  place: string
}
export interface Company {
  name: string
  type: string
  link: string | null
  source: "list" | "feed"
  board_url: string | null
  platform: string | null
  status: string
  reason: string
  roles: ApiRole[]
}
export interface Change {
  change: "appeared" | "closed" | "reopened"
  company: string
  title: string
}
export interface HiringData {
  run: { id: number; at: string; attempted: number; fetched: number; failed: number } | null
  companies: Company[]
  changes: Change[]
  open: { list: number; feed: number }
}
export interface Role extends ApiRole {
  id: string
  company: string
  source: Company["source"]
  /** days before the last run; null when no date is given */
  age: number | null
}

/** What the funding watch knows about one company: /api/backers, by company name. */
export interface Backing {
  site: string | null
  description: string | null
  topics: string[]
  funders: string[]
  grants: Grant[]
}
export interface Backers {
  topics: { key: string; label: string }[]
  funders: FunderName[]
  companies: Record<string, Backing>
  /** organisations on any of my topics: the Funding tab's count */
  on_topic: number
}

const DAY = 864e5
export const lastDay = (data: HiringData) => (data.run ? data.run.at : new Date().toISOString()).slice(0, 10)
const noon = (iso: string) => Date.parse(iso + "T12:00Z")
export const addDays = (iso: string, days: number) => new Date(noon(iso) + days * DAY).toISOString().slice(0, 10)

export function toRoles(data: HiringData): Role[] {
  const ref = noon(lastDay(data))
  return data.companies.flatMap((c, i) =>
    c.roles.map((r, j) => ({ ...r, id: `${i}-${j}`, company: c.name, source: c.source, age: r.posted ? Math.round((ref - noon(r.posted)) / DAY) : null })))
}

/* --- when a role was posted: "7" is the last 7 days, "2026-11-01..2026-12-01" a stretch of dates,
   open at an end left blank. "Last 7 days" stays true in a bookmark; a stretch stays put. --- */

export const POSTED: Record<string, string> = { "7": "Last 7 days", "30": "Last 30 days", "90": "Last 90 days", undated: "No date given" }

export function postedFits(r: Role, value: string): boolean {
  if (value === "undated") return r.age === null
  if (r.age === null || !r.posted) return false
  if (POSTED[value]) return r.age <= Number(value)
  const [from, to] = value.split("..")
  return to !== undefined && (!from || r.posted >= from) && (!to || r.posted <= to)
}

export function postedName(value: string): string {
  if (POSTED[value]) return POSTED[value]
  const [from, to] = value.split("..")
  const isDay = (d: string | undefined) => !!d && !Number.isNaN(noon(d))
  if (isDay(from) && isDay(to)) return `${day(from)} to ${day(to)}`
  return isDay(from) ? `since ${day(from)}` : isDay(to) ? `until ${day(to)}` : value
}

export const BOARDS: Record<string, string> = { list: "Companies on the list", feed: "80,000 Hours board" }
const UNKNOWN = "unknown"

export const HIRING_KEYS = ["kind", "level", "place", "posted", "topic", "funder", "company", "board"]

/** The filters. Without `backers` (still loading, or not readable) the two about funding know nothing. */
export function facets(backers: Backers | null): Facet<Role>[] {
  const topics: Record<string, string> = { ...Object.fromEntries((backers?.topics ?? []).map((t) => [t.key, t.label])), none: "None of my topics", [UNKNOWN]: "Not known" }
  const funders = new Map(backers?.funders.map((f) => [f.id, f.name]))
  const about = (r: Role) => backers?.companies[r.company]
  return [
    { key: "kind", label: "Kind", values: (r) => [r.kind] },
    { key: "level", label: "Level", values: (r) => [r.level],
      order: ["Intern or fellow", "Junior or entry", "Senior, staff or lead", "Head, director or above", "Not stated"] },
    { key: "place", label: "Place", values: (r) => [r.place] },
    { key: "posted", label: "Posted", values: () => [], test: postedFits, name: postedName },
    { key: "topic", label: "Works on", order: Object.keys(topics), name: (v) => topics[v] ?? v,
      values: (r) => { const o = about(r); return !o ? [UNKNOWN] : o.topics.length ? o.topics : ["none"] } },
    { key: "funder", label: "Funded by", name: (v) => (v === UNKNOWN ? "Not known" : funders.get(v) ?? v),
      values: (r) => about(r)?.funders ?? [UNKNOWN] },
    { key: "company", label: "Company", values: (r) => [r.company] },
    { key: "board", label: "Board", values: (r) => [r.source], order: Object.keys(BOARDS), name: (v) => BOARDS[v] ?? v },
  ]
}

export const SEARCH_FIELDS: Field<Role>[] = [
  { text: (r) => r.title, weight: 8 },
  { text: (r) => r.company, weight: 5 },
  { text: (r) => `${r.location} ${r.place}`, weight: 3 },
  { text: (r) => `${r.department} ${r.kind} ${r.tags}`, weight: 1 },
]

export const ROLE_SORTS = ["title", "company", "location", "kind", "posted"] as const

const newest = (a: Role, b: Role) =>
  (b.posted ?? "").localeCompare(a.posted ?? "") || a.company.localeCompare(b.company) || a.title.localeCompare(b.title)

/** By a column, else best match when searching (every score is the same without a search), else newest. */
export function sortRoles(hits: { row: Role; score: number }[], sort: Sort | null): Role[] {
  const key = sort?.key as (typeof ROLE_SORTS)[number]
  return [...hits]
    .sort((a, b) => (sort ? compare(a.row[key], b.row[key], sort.desc) : b.score - a.score) || newest(a.row, b.row))
    .map((h) => h.row)
}

/* --- the companies view --- */

export interface CompanyRoles { company: Company; roles: Role[] }

const ABOUT_ROLES = ["kind", "level", "place", "posted", "topic", "funder"]

/** Companies with matching roles, most first; with `all`, also those with no open role at all. */
export function byCompany(data: HiringData, roles: Role[], opts: { all: boolean; chosen: Selections; terms: string[][] }): CompanyRoles[] {
  const own = new Map<string, Role[]>()
  for (const r of roles) own.set(r.company, [...(own.get(r.company) ?? []), r])
  const { chosen, terms } = opts
  const showEmpty = opts.all && !ABOUT_ROLES.some((k) => chosen[k]?.length)
  const wanted = (c: Company) =>
    (!chosen.board?.length || chosen.board.includes(c.source)) &&
    (!chosen.company?.length || chosen.company.includes(c.name)) &&
    matchesTerms(`${c.name} ${c.link ?? ""}`, terms)
  return data.companies
    .filter((c) => own.has(c.name) || (showEmpty && !c.roles.length && wanted(c)))
    .map((company) => ({ company, roles: own.get(company.name) ?? [] }))
    .sort((a, b) => b.roles.length - a.roles.length || a.company.name.localeCompare(b.company.name))
}

/** One kind of change by company, most first; a title listed several times is counted, not repeated. */
export function groupChanges(changes: Change[], kind: Change["change"]) {
  const own = changes.filter((c) => c.change === kind)
  const companies = new Map<string, Map<string, number>>()
  for (const { company, title } of own) {
    const titles = companies.get(company) ?? new Map<string, number>()
    companies.set(company, titles.set(title, (titles.get(title) ?? 0) + 1))
  }
  return {
    total: own.length,
    companies: [...companies]
      .map(([name, titles]) => ({ name, total: [...titles.values()].reduce((a, b) => a + b, 0), titles: [...titles].map(([title, times]) => ({ title, times })) }))
      .sort((a, b) => b.total - a.total || a.name.localeCompare(b.name)),
  }
}

const REASONS: Record<string, string> = {
  no_board_url: "no job board address",
  unrecognised_url: "a board address Scout does not recognise",
  no_token_in_url: "a board address with no board name in it",
  platform_unsupported: "a job system Scout cannot read yet",
  board_unreachable: "a board that did not answer",
  board_empty: "a board with no open roles",
}

export function companyStatus(c: Company): string {
  if (c.source === "feed") return "From the 80,000 Hours board"
  if (c.status === "resolved") return `Reads its ${c.platform} board`
  if (c.status === "not tracked") return `Not tracked: listed as ${c.type}, not an employer`
  return `Cannot see its roles: ${REASONS[c.reason] ?? (c.reason || "no board yet")}`
}
