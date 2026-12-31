/* Who funds what: the shape of /api/funding, its filters, and its orderings. */

import type { Facet } from "./facets"
import { day, num } from "./format"
import type { Field } from "./search"
import { compare, type Sort } from "./sort"

export interface FunderName { id: string; name: string; kind: string; url: string | null }
export interface Funder extends FunderName {
  reader: string
  note: string | null
  focus: string | null
  last_fetched_at: string | null
  last_status: string | null
  last_error: string | null
  left_out: number | null
}
export interface Grant {
  funder: string
  amount_usd: number | null
  amount_text: string | null
  round: string | null
  year: number | null
  purpose: string | null
  url: string | null
  /** still on the funder's page */
  listed: boolean
}
export interface Org {
  key: string
  name: string
  site: string | null
  url: string | null
  kind: string
  description: string | null
  described_by: string | null
  on_map: boolean
  ai: boolean
  topics: string[]
  terms: string[]
  focus_from: string[]
  funders: string[]
  grants: Grant[]
  total_usd: number | null
  latest_year: number | null
  hiring: { company: string; open: number } | null
}
export interface FundingData { funders: Funder[]; topics: { key: string; label: string }[]; orgs: Org[] }

export const FUNDER_KINDS: Record<string, string> = { philanthropy: "Philanthropy", government: "Government", venture: "Venture capital" }
const ORG_KINDS: Record<string, string> = { company: "Company", nonprofit: "Nonprofit", university: "University", organisation: "Other" }
export const DESCRIBED: Record<string, string> = { funder: "a funder's portfolio page", "field map": "the AI safety field map", "own site": "its own site" }

export const FUNDING_KEYS = ["topic", "funder", "fkind", "orgkind", "hiring"]

export function fundingFacets(data: FundingData): Facet<Org>[] {
  const topics: Record<string, string> = { ...Object.fromEntries(data.topics.map((t) => [t.key, t.label])), ai: "About AI, none of my topics", none: "Not about AI, or not known" }
  const funders = new Map(data.funders.map((f) => [f.id, f]))
  const hiring: Record<string, string> = { yes: "Hiring now", no: "No open roles seen" }
  return [
    { key: "topic", label: "Works on", values: (o) => (o.topics.length ? o.topics : [o.ai ? "ai" : "none"]), order: Object.keys(topics), name: (v) => topics[v] ?? v },
    { key: "funder", label: "Funded by", values: (o) => o.funders, name: (v) => funders.get(v)?.name ?? v },
    { key: "fkind", label: "Kind of funder", values: (o) => [...new Set(o.funders.map((f) => funders.get(f)?.kind ?? ""))], order: Object.keys(FUNDER_KINDS), name: (v) => FUNDER_KINDS[v] ?? v },
    { key: "orgkind", label: "Kind of organisation", values: (o) => [o.kind], order: Object.keys(ORG_KINDS), name: (v) => ORG_KINDS[v] ?? v },
    { key: "hiring", label: "Hiring", values: (o) => [o.hiring ? "yes" : "no"], order: Object.keys(hiring), name: (v) => hiring[v] ?? v },
  ]
}

export function fundingFields(data: FundingData): Field<Org>[] {
  const names = new Map(data.funders.map((f) => [f.id, f.name]))
  return [
    { text: (o) => `${o.name} ${o.site ?? ""}`, weight: 8 },
    { text: (o) => o.funders.map((f) => names.get(f)).join(" "), weight: 4 },
    { text: (o) => o.description ?? "", weight: 2 },
    { text: (o) => o.grants.map((g) => g.purpose ?? "").join(" "), weight: 1 },
  ]
}

export const ORG_SORTS: Record<string, (o: Org) => string | number | null> = {
  name: (o) => o.name, funders: (o) => o.funders.length, money: (o) => o.total_usd, year: (o) => o.latest_year, hiring: (o) => o.hiring?.open ?? null,
}

/** By a column, else best match when searching, else most funders first. */
export function sortOrgs(hits: { row: Org; score: number }[], sort: Sort | null): Org[] {
  const usual = (a: Org, b: Org) => b.funders.length - a.funders.length || compare(a.latest_year, b.latest_year, true) || a.name.localeCompare(b.name)
  return [...hits]
    .sort((a, b) => (sort ? compare(ORG_SORTS[sort.key](a.row), ORG_SORTS[sort.key](b.row), sort.desc) : b.score - a.score) || usual(a.row, b.row))
    .map((h) => h.row)
}

export function funderTotals(data: FundingData) {
  const totals = new Map(data.funders.map((f) => [f.id, { all: 0, onTopic: 0 }]))
  for (const o of data.orgs) for (const f of o.funders) {
    const t = totals.get(f)
    if (t) { t.all++; if (o.topics.length) t.onTopic++ }
  }
  return totals
}

export const wasRead = (f: Funder) => f.reader !== "none" && f.last_status === "ok"
export function funderStatus(f: Funder): string {
  if (f.reader === "none") return `Not read: ${f.note ?? "no way to read it yet"}`
  if (f.last_status === "error") return `Last read failed${f.last_fetched_at ? ` ${day(f.last_fetched_at)}` : ""}: ${f.last_error ?? "no reason given"}`
  if (!f.last_fetched_at) return "Not read yet"
  return `Read ${day(f.last_fetched_at)}${f.left_out ? `; ${num(f.left_out)} grants to people left out` : ""}`
}
