/* Filters that count what each choice would leave. A row passes when, for every filter
   in use, it has at least one of the chosen values. */

export interface Facet<T> {
  key: string
  label: string
  values: (row: T) => string[]
  /** for choices that are not a fixed list, such as a stretch of dates: does the row fit? */
  test?: (row: T, value: string) => boolean
  /** fixed order for the choices; without it, the most common come first */
  order?: readonly string[]
  /** what to call a value on screen, when that is not the value itself */
  name?: (value: string) => string
}

export type Selections = Record<string, string[]>

export interface Option {
  value: string
  label: string
  count: number
}

export const facetName = <T>(facet: Facet<T>, value: string) => facet.name?.(value) ?? value

export const passes = <T>(row: T, facets: Facet<T>[], chosen: Selections, except?: string) =>
  facets.every((f) => {
    const want = chosen[f.key]
    return f.key === except || !want?.length || (f.test ? want.some((v) => f.test!(row, v)) : f.values(row).some((v) => want.includes(v)))
  })

/** The choices of one filter, counted given every other filter. A chosen value stays listed at 0. */
export function facetOptions<T>(rows: T[], facets: Facet<T>[], facet: Facet<T>, chosen: Selections): Option[] {
  const counts = new Map<string, number>((chosen[facet.key] ?? []).map((v) => [v, 0]))
  for (const row of rows)
    if (passes(row, facets, chosen, facet.key)) for (const v of facet.values(row)) counts.set(v, (counts.get(v) ?? 0) + 1)
  const options = [...counts].map(([value, count]) => ({ value, count, label: facetName(facet, value) }))
  const { order } = facet
  return order
    ? options.sort((a, b) => order.indexOf(a.value) - order.indexOf(b.value))
    : options.sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
}

export const toggle = (values: string[] = [], value: string) =>
  values.includes(value) ? values.filter((v) => v !== value) : [...values, value]

/** How many filters each tab has, so the box is as tall before its data as after. */
export const FILTER_COUNT: Record<string, number> = { new: 4, archive: 3, picked: 4, hiring: 8, funding: 5, map: 8 }
