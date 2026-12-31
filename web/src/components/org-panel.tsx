import { GrantList } from "@/components/grant-list"
import { Out } from "@/components/list-parts"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { count, money, safeUrl } from "@/lib/format"
import { DESCRIBED, type FundingData, type Org } from "@/lib/funding"

/** One organisation: what it does, why it counts as on a topic, and every grant or listing. */
export function OrgPanel({ org: o, data, onClose, onRoles, onMap }: { org: Org | null; data: FundingData; onClose: () => void; onRoles: (company: string) => void; onMap?: (company: string) => void }) {
  const topic = (key: string | null | undefined) => data.topics.find((t) => t.key === key)?.label ?? ""
  const site = safeUrl(o?.url)
  const byFocus = data.funders.filter((f) => o?.focus_from.includes(f.id))
  const why = o ? [
    o.on_map && "On the AI safety field map.",
    byFocus.length > 0 && `Counted as ${topic(byFocus[0].focus)} because ${byFocus.map((f) => f.name).join(" and ")} funds it.`,
    o.terms.length > 0 && `Matched: ${o.terms.slice(0, 6).map((t) => t.replace(/\*$/, "…")).join(", ")}.`,
  ].filter(Boolean).join(" ") : ""
  return (
    <Sheet open={!!o} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="data-[side=right]:w-full data-[side=right]:sm:max-w-lg">
        {o && (
          <>
            <SheetHeader className="pr-12">
              <SheetTitle className="text-xl">{o.name}</SheetTitle>
              <SheetDescription>{[count(o.funders.length, "funder"), o.total_usd && `${money(o.total_usd)} in listed grants`, o.latest_year && `latest ${o.latest_year}`].filter(Boolean).join(" · ")}</SheetDescription>
              {site && <div className="mt-1"><Out href={site}>{o.site}</Out></div>}
            </SheetHeader>
            <div className="flex-1 space-y-6 overflow-y-auto px-4 pb-4">
              {o.description && (
                <div>
                  <p className="leading-relaxed">{o.description}</p>
                  {o.described_by && DESCRIBED[o.described_by] && <p className="mt-1 text-xs text-muted-foreground">From {DESCRIBED[o.described_by]}</p>}
                </div>
              )}
              {(o.topics.length > 0 || why) && (
                <section>
                  <h3 className="mb-2 font-medium">Works on</h3>
                  <div className="flex flex-wrap gap-2">{o.topics.map((t) => <Badge key={t} variant="outline">{topic(t)}</Badge>)}</div>
                  {why && <p className="mt-2 text-xs text-muted-foreground">{why}</p>}
                </section>
              )}
              <section>
                <h3 className="mb-2 font-medium">{count(o.grants.length, "grant or listing", "grants and listings")}</h3>
                <GrantList grants={o.grants} funders={data.funders} />
              </section>
            </div>
            {o.hiring && <SheetFooter><Button size="lg" onClick={() => onRoles(o.hiring!.company)}>Show its {count(o.hiring.open, "open role")}</Button>{onMap && <Button variant="outline" size="lg" onClick={() => onMap(o.hiring!.company)}>Show on the map</Button>}</SheetFooter>}
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
