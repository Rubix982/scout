/* The research tabs: New, Archive and Picked. */

import type { Facet } from "./facets"
import { day, longDay, month } from "./format"
import type { Field } from "./search"

export type PickStatus = "picked" | "started" | "done" | "dropped"
export interface Item {
  item_id: string
  url: string | null
  title: string
  summary: string
  authors: string
  published: string | null
  first_seen: string
  baseline: boolean
  why: string | null
  noted_on: string | null
  source_id: string
  source: string
  saved_by_hand: boolean
  followed_closely: boolean
  field: string
  matched: string[]
  status: "waiting" | "in a note" | "set aside"
  /** null for a pick whose source is no longer followed */
  tab: "new" | "archive" | null
  pick: { picked_at: string; why: string | null; status: PickStatus; folder: string | null } | null
}
export interface Meta {
  tabs: Record<"new" | "archive" | "picked", number>
  fields: { key: string; label: string }[]
  sources: { id: string; name: string }[]
  last_fetch: { at: string | null; ok: number; failed: number }
  writeups_dir: string
  open_cards: string[]
  /** where the public copy comes from; only that copy has it */
  repo?: string
}
export type ResearchTab = keyof Meta["tabs"]
export const RESEARCH: Record<ResearchTab, string> = { new: "New", archive: "Archive", picked: "Picked" }

export const onTab = (i: Item, tab: ResearchTab) => (tab === "picked" ? !!i.pick : i.tab === tab)

const NOTE: Record<Item["status"], string> = { "in a note": "In a note", "set aside": "Set aside", waiting: "Not in a note yet" }
export const PICK: Record<PickStatus, string> = { picked: "Picked", started: "Writeup started", done: "Done", dropped: "Dropped" }

export const RESEARCH_KEYS = ["field", "source", "note", "pick", "marked"]

export function researchFacets(tab: ResearchTab, meta: Meta): Facet<Item>[] {
  const fields = Object.fromEntries(meta.fields.map((f) => [f.key, f.label]))
  const sources = Object.fromEntries(meta.sources.map((s) => [s.id, s.name]))
  const marks: Record<string, string> = { closely: "Followed closely", hand: "Saved by hand" }
  return [
    { key: "field", label: "Field", values: (i) => [i.field], name: (v) => fields[v] ?? v },
    { key: "source", label: "Source", values: (i) => [i.source_id], name: (v) => sources[v] ?? v },
    // everything in the archive was there before the notes began, so its status says nothing
    ...(tab === "new" ? [{ key: "note", label: "Daily note", values: (i: Item) => [i.status], order: Object.keys(NOTE), name: (v: string) => NOTE[v as Item["status"]] ?? v }] : []),
    ...(tab === "picked" ? [{ key: "pick", label: "Progress", values: (i: Item) => (i.pick ? [i.pick.status] : []), order: Object.keys(PICK), name: (v: string) => PICK[v as PickStatus] ?? v }] : []),
    { key: "marked", label: "Marked", values: (i) => [i.followed_closely && "closely", i.saved_by_hand && "hand"].filter((v) => v !== false), order: Object.keys(marks), name: (v) => marks[v] ?? v },
  ]
}

export const RESEARCH_FIELDS: Field<Item>[] = [
  { text: (i) => i.title, weight: 8 },
  { text: (i) => i.authors, weight: 4 },
  { text: (i) => i.source, weight: 4 },
  { text: (i) => i.summary, weight: 1 },
]

const byKey = (key: (i: Item) => string[]) => (a: Item, b: Item) => {
  const x = key(a), y = key(b)
  for (let n = 0; n < x.length; n++) if (x[n] !== y[n]) return x[n] < y[n] ? 1 : -1
  return 0
}
const NEWEST: Record<ResearchTab, (a: Item, b: Item) => number> = {
  new: byKey((i) => [i.first_seen.slice(0, 10), i.published ?? "", i.first_seen]),
  archive: byKey((i) => [i.published ?? "", i.first_seen]),
  picked: byKey((i) => [i.pick?.picked_at ?? ""]),
}

/** Newest first, or the best match first when there is a search. */
export const sortItems = (hits: { row: Item; score: number }[], tab: ResearchTab, searching: boolean) =>
  [...hits].sort((a, b) => (searching ? b.score - a.score : 0) || NEWEST[tab](a.row, b.row)).map((h) => h.row)

/** The heading an item sits under: the day it was found or picked, the month it was published. */
export function groupOf(i: Item, tab: ResearchTab): string {
  if (tab === "archive") return month(i.published ?? i.first_seen)
  return tab === "picked" ? `Picked ${longDay(i.pick!.picked_at)}` : longDay(i.first_seen)
}

export function noteStatus(i: Item): string {
  if (i.baseline) return "Already published when first fetched"
  if (i.status === "waiting" || !i.noted_on) return "Not in a note yet"
  return i.status === "in a note" ? `In the ${day(i.noted_on)} note` : `Set aside ${day(i.noted_on)}`
}
