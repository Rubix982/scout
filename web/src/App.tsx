import { useEffect, useState, type ReactNode } from "react"
import { Placeholder } from "@/components/placeholder"
import { SiteHeader } from "@/components/site-header"
import { Button } from "@/components/ui/button"
import { useResource, type Resource } from "@/lib/api"
import { keepCounts, lastCounts, withLast } from "@/lib/counts"
import { FUNDING_KEYS, type FundingData } from "@/lib/funding"
import { HIRING_KEYS, type Backers, type HiringData } from "@/lib/hiring"
import { RESEARCH_KEYS, type Item, type Meta, type ResearchTab as Research } from "@/lib/research"
import { BLANK, useUrlState, type PageState } from "@/lib/url-state"
import { FundingTab } from "@/tabs/funding"
import { HiringTab } from "@/tabs/hiring"
import { ResearchTab } from "@/tabs/research"

const KEYS = [...new Set([...RESEARCH_KEYS, ...HIRING_KEYS, ...FUNDING_KEYS])]

export function App() {
  const [state, update] = useUrlState(KEYS)
  const { tab } = state
  const meta = useResource<Meta>("/api/meta")
  const items = useResource<Item[]>("/api/everything")
  const hiring = useResource<HiringData>("/api/hiring")
  // the server answers one question at a time, and the first about funding takes seconds: it goes last
  const quick = meta.settled && items.settled && hiring.settled
  const backers = useResource<Backers>("/api/backers", quick)
  const funding = useResource<FundingData>("/api/funding", quick && tab === "funding")

  const go = (next: string, patch: Partial<PageState> = {}) => { update({ ...BLANK, tab: next, ...patch }); scrollTo({ top: 0 }) }
  const [last] = useState(lastCounts)
  const counts = withLast(last, {
    ...meta.data?.tabs,
    hiring: hiring.data?.companies.reduce((n, c) => n + c.roles.length, 0),
    funding: backers.data?.on_topic,
  })
  const known = JSON.stringify(counts)
  useEffect(() => keepCounts(JSON.parse(known)), [known])

  return (
    <div className="mx-auto max-w-[1840px] px-[22px] py-7 min-[900px]:px-14 min-[900px]:py-11">
      <SiteHeader tab={tab} counts={counts} onTab={go} />
      {tab === "hiring" ? (
        <Ready tab={tab} of={[hiring]}>{() => <HiringTab data={hiring.data!} backers={backers.data} problem={backers.data ? "" : backers.error} state={state} update={update} />}</Ready>
      ) : tab === "funding" ? (
        <Ready tab={tab} of={[funding]} note="Working out who funds what. The first time takes a few seconds.">
          {() => <FundingTab data={funding.data!} state={state} update={update} onRoles={(company) => go("hiring", { chosen: { company: [company] } })} />}
        </Ready>
      ) : (
        <Ready tab={tab} of={[items, meta]}>
          {() => <ResearchTab key={tab} tab={tab as Research} items={items.data!} meta={meta.data!} state={state} update={update} onTab={go}
            onChanged={() => Promise.all([items.reload(), meta.reload()])} />}
        </Ready>
      )}
    </div>
  )
}

/** Its content once everything it needs is here; until then a placeholder, or what went wrong. */
function Ready({ tab, of, note = "Reading…", children }: { tab: string; of: Resource<unknown>[]; note?: string; children: () => ReactNode }) {
  if (of.every((r) => r.data)) return children()
  const failed = of.filter((r) => r.error && !r.data)
  if (failed.length) return (
    <div role="alert" className="space-y-4 py-20 text-center">
      <p>{failed[0].error}</p>
      <Button variant="outline" onClick={() => failed.forEach((r) => void r.reload())}>Try again</Button>
    </div>
  )
  return <Placeholder tab={tab} note={note} />
}
