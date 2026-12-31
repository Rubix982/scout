import { useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { cn } from "cn"
import { Highlight } from "@/components/highlight"
import { Badge } from "@/components/ui/badge"
import { day, safeUrl } from "@/lib/format"
import { noteStatus, type Item } from "@/lib/research"

function Summary({ text, terms }: { text: string; terms: string[][] }) {
  const ref = useRef<HTMLParagraphElement>(null)
  const [open, setOpen] = useState(false)
  const [long, setLong] = useState(false)
  useLayoutEffect(() => {
    const el = ref.current!
    const measure = () => { if (el.classList.contains("line-clamp-3")) setLong(el.scrollHeight > el.clientHeight + 4) }
    measure() // before the first draw, or the button would arrive a frame late and push the list down
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => watch.disconnect()
  }, [text])
  return (
    <div className="max-w-[110ch] text-muted-foreground">
      <p ref={ref} className={cn("leading-relaxed", !open && "line-clamp-3")}><Highlight text={text} terms={terms} /></p>
      {long && <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="cursor-pointer text-sm text-primary hover:underline">{open ? "Show less" : "Show more"}</button>}
    </div>
  )
}

export function ItemCard({ item: i, field, terms, children }: { item: Item; field: string; terms: string[][]; children: ReactNode }) {
  const url = safeUrl(i.url), title = <Highlight text={i.title} terms={terms} />
  return (
    <li className={cn("space-y-2 px-4 py-4 sm:px-5", i.pick && "bg-pick/5 shadow-[inset_3px_0_0_var(--pick)]")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
        <Badge variant="outline" title="The field this item matches best">{field}</Badge>
        <span className="text-foreground"><Highlight text={i.source} terms={terms} /></span>
        <span>{i.published ? day(i.published) : `Seen ${day(i.first_seen)}`}</span>
        <span>{noteStatus(i)}</span>
        {i.followed_closely && <span className="text-primary">Followed closely</span>}
        {i.saved_by_hand && <span className="text-primary">Saved by hand</span>}
      </div>
      <h3 className="text-lg leading-snug font-medium">
        {url ? <a href={url} target="_blank" rel="noopener noreferrer" className="underline-offset-4 hover:underline">{title}</a> : title}
      </h3>
      {i.authors && <p className="line-clamp-2 text-sm text-muted-foreground" title={i.authors}><Highlight text={i.authors} terms={terms} /></p>}
      {i.summary && <Summary text={i.summary} terms={terms} />}
      {i.why && <p className="border-l-2 border-primary pl-3 text-sm">Why you saved it: {i.why}</p>}
      {i.matched.length > 0 && <p className="text-xs text-muted-foreground">Matched {i.matched.slice(0, 5).map((t) => t.replace(/\*$/, "…")).join(", ")}</p>}
      {children}
    </li>
  )
}
