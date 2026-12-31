import { useMemo, useState } from "react"
import { FilterTrigger } from "@/components/facet-filter"
import { Button } from "@/components/ui/button"
import { HistogramRange } from "@/components/ui/histogram-range"
import { Popover, PopoverContent } from "@/components/ui/popover"
import { day, num } from "@/lib/format"
import { POSTED, addDays, postedFits, postedName, type Role } from "@/lib/hiring"

const WEEKS = 52
const SPAN = WEEKS * 7 - 1

/** When a role was posted: a preset, or a stretch of the last year dragged on a chart of it.
    `roles` are what every other filter leaves; `last` is the day of the last run. */
export function PostedFilter({ roles, last, chosen, onChange }: {
  roles: Role[]
  last: string
  chosen: string[]
  onChange: (values: string[]) => void
}) {
  const first = addDays(last, -SPAN)
  const toDay = (n: number) => addDays(first, n)
  const { days, older, undated } = useMemo(() => {
    const ages = roles.flatMap((r) => (r.age === null ? [] : [Math.max(0, r.age)]))
    const days = ages.filter((a) => a <= SPAN).map((a) => SPAN - a)
    return { days, older: ages.length - days.length, undated: roles.length - ages.length }
  }, [roles])

  const value = chosen[0] ?? ""
  const [from, to] = value.includes("..") ? value.split("..") : ["", ""]
  const toNumber = (iso: string, otherwise: number) => {
    const n = Math.round((Date.parse(iso) - Date.parse(first)) / 864e5)
    return iso && !Number.isNaN(n) ? Math.min(SPAN, Math.max(0, n)) : otherwise
  }
  const applied: [number, number] = POSTED[value] && value !== "undated"
    ? [SPAN - Number(value), SPAN] : [toNumber(from, 0), toNumber(to, SPAN)]
  // while dragging the chart follows the hand; the list changes once it lets go
  const [drag, setDrag] = useState<[number, number] | null>(null)

  const commit = ([lo, hi]: [number, number]) => {
    setDrag(null)
    onChange(lo === 0 && hi === SPAN ? [] : [`${lo === 0 ? "" : toDay(lo)}..${hi === SPAN ? "" : toDay(hi)}`])
  }

  return (
    <Popover>
      <FilterTrigger label="Posted" names={chosen.map(postedName)} />
      <PopoverContent align="start" className="w-96 max-w-[calc(100vw-2rem)] gap-4 p-4">
        <div className="grid grid-cols-2 gap-2">
          {Object.entries(POSTED).map(([key, name]) => (
            <Button key={key} variant="outline" aria-pressed={value === key} onClick={() => onChange(value === key ? [] : [key])}
              className="justify-between aria-pressed:border-primary aria-pressed:text-primary">
              {name}<span className="font-mono text-xs text-muted-foreground">{num(roles.filter((r) => postedFits(r, key)).length)}</span>
            </Button>
          ))}
        </div>
        <HistogramRange
          aria-label="Roles posted each week of the last year"
          data={days} min={0} max={SPAN} bins={WEEKS} minStepsBetweenThumbs={1}
          value={drag ?? applied} onValueChange={setDrag} onValueCommit={commit}
          formatValue={(n) => day(toDay(n))} minThumbLabel="Posted from" maxThumbLabel="Posted until"
          showValues showCount renderCount={(n) => `${num(n)} ${n === 1 ? "role" : "roles"}`}
        />
        {(older > 0 || undated > 0) && (
          <p className="text-xs text-muted-foreground">
            Not drawn: {[older && `${num(older)} posted before ${day(first)}`, undated && `${num(undated)} with no date`].filter(Boolean).join(", ")}.
          </p>
        )}
        {chosen.length > 0 && <Button variant="ghost" onClick={() => onChange([])}>Clear posted</Button>}
      </PopoverContent>
    </Popover>
  )
}
