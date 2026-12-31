/** An order chosen from a column header; in the address as "posted:desc". */
export interface Sort { key: string; desc: boolean }

export function parseSort(text: string, keys: readonly string[]): Sort | null {
  const [key, dir] = text.split(":")
  return keys.includes(key) ? { key, desc: dir === "desc" } : null
}
export const sortText = (s: Sort | null) => (s ? `${s.key}:${s.desc ? "desc" : "asc"}` : "")

/** Compare two values the chosen way up; blanks last either way. 0 leaves it to the caller's tie-break. */
export function compare(x: string | number | null, y: string | number | null, desc: boolean): number {
  const none = (v: typeof x) => v === null || v === ""
  if (none(x) || none(y)) return Number(none(x)) - Number(none(y))
  const up = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))
  return desc ? -up : up
}
