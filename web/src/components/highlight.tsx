import { highlightParts } from "@/lib/search"

export function Highlight({ text, terms }: { text: string; terms: string[][] }) {
  if (!terms.length) return text
  return highlightParts(text, terms).map((p, i) =>
    p.hit ? <mark key={i} className="rounded-xs bg-primary/25 text-inherit">{p.text}</mark> : p.text)
}
