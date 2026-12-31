/* Reading from and writing to the watch page's own server, or reading the public copy's files. */

import { useCallback, useEffect, useState } from "react"

/** Where the public copy keeps its data: it has no server, only a file for each answer. Null on the watch page itself. */
export const PUBLIC = typeof document === "undefined" ? null : document.querySelector<HTMLMetaElement>("meta[name=scout-data]")?.content ?? null

export async function api<T>(path: string, body?: object): Promise<T> {
  if (PUBLIC && body) throw new Error("This copy is read-only.")
  const r = await fetch(PUBLIC ? path.replace("/api/", PUBLIC) + ".json" : path, body && { method: "POST", headers: { "Content-Type": "application/json", "X-Scout-Page": "1" }, body: JSON.stringify(body) })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.error || `The request failed (${r.status}).`)
  return data
}

export interface Resource<T> { data: T | null; error: string; settled: boolean; reload: () => Promise<void> }

/** One answer from the server, asked for once `when` is true and kept until reloaded. */
export function useResource<T>(path: string, when = true): Resource<T> {
  const [state, setState] = useState<{ data: T | null; error: string }>({ data: null, error: "" })
  const reload = useCallback(
    () => api<T>(path).then((data) => setState({ data, error: "" }), (e: Error) => setState((s) => ({ ...s, error: e.message }))),
    [path])
  useEffect(() => { if (when) void reload() }, [when, reload])
  return { ...state, settled: !!(state.data || state.error), reload }
}
