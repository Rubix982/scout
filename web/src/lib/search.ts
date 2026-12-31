/* Search over rows held in the browser. Every word typed must match somewhere in a row;
   rows are ranked by where it matched. A word found nowhere is treated as a typo and
   replaced by the closest words that do occur, and the page says so. */

export interface Field<T> {
  text: (row: T) => string
  weight: number
}

export interface SearchIndex<T> {
  entries: { row: T; texts: string[] }[]
  weights: number[]
  words: Set<string>
}

export interface SearchResult<T> {
  hits: { row: T; score: number }[]
  /** for each word typed: the word itself, then any close spellings standing in for it */
  terms: string[][]
  corrections: { typed: string; used: string[] }[]
}

/** Lower case without accents, one character for one, so positions still line up. */
export const fold = (s: string) =>
  s.replace(/[^\x20-\x7e]/g, (c) => c.normalize("NFD")[0]).toLowerCase()

const isWordChar = (c: string) => /[\p{L}\p{N}]/u.test(c)
const wordsOf = (folded: string) => folded.match(/[\p{L}\p{N}]+/gu) ?? []

export const queryWords = (q: string) =>
  fold(q)
    .split(/\s+/)
    .map((w) => w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}+#]+$/gu, ""))
    .filter(Boolean)

/** Where a word occurs. One or two letters count only at the start of a word: "ai" is not in "maintain". */
function positions(folded: string, word: string): { at: number; start: boolean }[] {
  const found = []
  for (let at = folded.indexOf(word); at !== -1; at = folded.indexOf(word, at + word.length)) {
    const start = at === 0 || !isWordChar(folded[at - 1])
    if (start || word.length > 2) found.push({ at, start })
  }
  return found
}

function matchLevel(folded: string, word: string): 0 | 1 | 2 {
  const found = positions(folded, word)
  return found.some((p) => p.start) ? 2 : found.length ? 1 : 0
}

export const matchesTerms = (text: string, terms: string[][]) => {
  const folded = fold(text)
  return terms.every((group) => group.some((w) => matchLevel(folded, w) > 0))
}

/** Edits between two words, a swap of neighbours counting as one; anything over `max` is max + 1. */
export function editDistance(a: string, b: string, max: number): number {
  if (Math.abs(a.length - b.length) > max) return max + 1
  let before: number[] = []
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j)
  for (let i = 1; i <= a.length; i++) {
    const row = [i]
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1))
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], before[j - 2] + 1)
    }
    if (Math.min(...row) > max) return max + 1
    before = prev
    prev = row
  }
  return prev[b.length]
}

function closeWords(word: string, words: Set<string>): string[] {
  if (word.length < 4) return []
  let best = word.length < 8 ? 1 : 2
  let close: string[] = []
  for (const w of words) {
    const d = editDistance(word, w, best)
    if (d > best) continue
    if (d < best) {
      best = d
      close = []
    }
    close.push(w)
  }
  return close.sort()
}

export function buildIndex<T>(rows: T[], fields: Field<T>[]): SearchIndex<T> {
  const entries = rows.map((row) => ({ row, texts: fields.map((f) => fold(f.text(row))) }))
  const words = new Set(entries.flatMap((e) => e.texts.flatMap(wordsOf)))
  return { entries, weights: fields.map((f) => f.weight), words }
}

export function search<T>(index: SearchIndex<T>, q: string): SearchResult<T> {
  const corrections: SearchResult<T>["corrections"] = []
  const terms = queryWords(q).map((word) => {
    if (index.entries.some((e) => e.texts.some((t) => matchLevel(t, word)))) return [word]
    const used = closeWords(word, index.words)
    if (used.length) corrections.push({ typed: word, used })
    return [word, ...used]
  })
  const hits = []
  for (const { row, texts } of index.entries) {
    let score = 0
    const all = terms.every((group) => {
      const best = Math.max(...group.flatMap((w) => texts.map((t, i) => matchLevel(t, w) * index.weights[i])))
      score += best
      return best > 0
    })
    if (all) hits.push({ row, score })
  }
  return { hits, terms, corrections }
}

/** Split text into plain and matched pieces, for marking what a search found. */
export function highlightParts(text: string, terms: string[][]): { text: string; hit: boolean }[] {
  const folded = fold(text)
  const marked = new Array<boolean>(text.length).fill(false)
  for (const word of terms.flat()) for (const { at } of positions(folded, word)) marked.fill(true, at, at + word.length)
  const parts: { text: string; hit: boolean }[] = []
  for (let i = 0; i < text.length; i++) {
    const last = parts.at(-1)
    if (last && last.hit === marked[i]) last.text += text[i]
    else parts.push({ text: text[i], hit: marked[i] })
  }
  return parts
}
