import type { ReactNode } from "react"
import { GrantList } from "@/components/grant-list"
import { Out } from "@/components/list-parts"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { count, safeUrl } from "@/lib/format"
import { companyStatus, type Backers, type Company } from "@/lib/hiring"

/** One company: what it does, what it works on, who funds it, and a way to its roles. */
export function CompanyPanel({ company, backers, problem, onClose, onOnly, action }: {
  company: Company | null
  backers: Backers | null
  /** why there is no funding data, when there is none */
  problem: string
  onClose: () => void
  onOnly: (name: string) => void
  /** one more button, for a company whose funders or topics are known */
  action?: (name: string) => ReactNode
}) {
  const known = company && backers?.companies[company.name]
  const site = safeUrl(company?.link) ?? (known?.site ? `https://${known.site}/` : undefined)
  const board = company?.status === "resolved" && company.source !== "feed" ? safeUrl(company.board_url) : undefined
  const topics = backers?.topics.filter((t) => known?.topics.includes(t.key)) ?? []
  return (
    <Sheet open={!!company} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="data-[side=right]:w-full data-[side=right]:sm:max-w-md">
        {company && (
          <>
            <SheetHeader className="pr-12">
              <SheetTitle className="text-xl">{company.name}</SheetTitle>
              <SheetDescription>{companyStatus(company)}</SheetDescription>
              <div className="mt-1 flex gap-4">
                {site && <Out href={site}>{new URL(site).hostname.replace(/^www\./, "")}</Out>}
                {board && <Out href={board}>Job board</Out>}
              </div>
            </SheetHeader>
            <div className="flex-1 space-y-6 overflow-y-auto px-4">
              {known?.description && <p className="leading-relaxed">{known.description}</p>}
              {topics.length > 0 && (
                <section>
                  <h3 className="mb-2 font-medium">Works on</h3>
                  <div className="flex flex-wrap gap-2">{topics.map((t) => <Badge key={t.key} variant="outline">{t.label}</Badge>)}</div>
                </section>
              )}
              <section>
                <h3 className="mb-2 font-medium">Funded by</h3>
                {known ? (
                  <GrantList grants={known.grants} funders={backers!.funders} />
                ) : (
                  <p className="text-muted-foreground">
                    {backers ? "Not known. None of the funders Scout reads lists this company." : problem || "Reading who funds what…"}
                  </p>
                )}
              </section>
            </div>
            <SheetFooter>
              {company.roles.length
                ? <Button size="lg" onClick={() => onOnly(company.name)}>Show only its {count(company.roles.length, "open role")}</Button>
                : <p className="text-muted-foreground">No open roles that Scout can see.</p>}
              {known && company.roles.length > 0 && action?.(company.name)}
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
