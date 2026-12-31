/* The number beside each tab. The last ones seen are shown until the new ones arrive, so the tabs do not move. */

export type Counts = Record<string, number | undefined>

const KEY = "scout.counts"

/** What is known now, and what was last known for the rest. */
export const withLast = (last: Counts, now: Counts): Counts =>
  ({ ...last, ...Object.fromEntries(Object.entries(now).filter(([, n]) => n !== undefined)) })

export function lastCounts(): Counts {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(KEY) ?? "{}")
    return Object.fromEntries(Object.entries(kept ?? {}).filter(([, n]) => typeof n === "number"))
  } catch { return {} } // storage switched off, or not ours
}

export function keepCounts(counts: Counts) {
  try { localStorage.setItem(KEY, JSON.stringify(counts)) } catch { /* only costs a steady first draw */ }
}
