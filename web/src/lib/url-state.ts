/* Filters live in the address bar, so a refresh, a bookmark or the Back button keeps them. */

import { useCallback, useEffect, useRef, useState } from "react"
import type { Selections } from "./facets"

export interface PageState {
  tab: string
  q: string
  view: string
  sort: string
  /** also show what the tab leaves out at first: companies with no roles, organisations off my topics */
  all: boolean
  chosen: Selections
}

export const TABS = ["new", "archive", "picked", "hiring", "funding", "map"]
export const BLANK: PageState = { tab: "new", q: "", view: "", sort: "", all: false, chosen: {} }

export function parseState(query: string, facetKeys: readonly string[]): PageState {
  const p = new URLSearchParams(query)
  const chosen: Selections = {}
  for (const key of facetKeys) {
    const values = [...new Set(p.getAll(key))].filter(Boolean)
    if (values.length) chosen[key] = values
  }
  const tab = p.get("tab") ?? ""
  return { tab: TABS.includes(tab) ? tab : BLANK.tab, q: p.get("q") ?? "", view: p.get("view") ?? "", sort: p.get("sort") ?? "", all: p.get("all") === "1", chosen }
}

/** The address to start from. The page before this one named its tabs `#hiring`; those links still work. */
export const startQuery = (query: string, hash: string) => (!query && TABS.includes(hash.slice(1)) ? `?tab=${hash.slice(1)}` : query)

export function toQuery(s: PageState): string {
  const p = new URLSearchParams()
  if (s.tab !== BLANK.tab) p.set("tab", s.tab)
  if (s.q.trim()) p.set("q", s.q.trim())
  for (const [key, values] of Object.entries(s.chosen)) for (const v of values) p.append(key, v)
  if (s.view) p.set("view", s.view)
  if (s.sort) p.set("sort", s.sort)
  if (s.all) p.set("all", "1")
  const text = p.toString()
  return text ? `?${text}` : ""
}

export function useUrlState(facetKeys: readonly string[]) {
  const [state, setState] = useState(() => parseState(startQuery(location.search, location.hash), facetKeys))
  const current = useRef(state)
  const timer = useRef<number | undefined>(undefined)

  /* Typing rewrites the address after a pause (Safari refuses more than 100 changes in
     30 seconds); any other change is a step the Back button can undo. */
  const update = useCallback((patch: Partial<PageState>) => {
    const next = { ...current.current, ...patch }
    current.current = next
    setState(next)
    const write = (how: "pushState" | "replaceState") => history[how](null, "", location.pathname + toQuery(next))
    clearTimeout(timer.current)
    if (Object.keys(patch).join() === "q") timer.current = window.setTimeout(() => write("replaceState"), 300)
    else if (toQuery(next) !== location.search) write("pushState")
  }, [])

  useEffect(() => {
    const back = () => {
      clearTimeout(timer.current)
      current.current = parseState(location.search, facetKeys)
      setState(current.current)
    }
    addEventListener("popstate", back)
    return () => {
      clearTimeout(timer.current)
      removeEventListener("popstate", back)
    }
  }, [facetKeys])

  return [state, update] as const
}
