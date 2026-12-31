import { ChevronRightIcon } from "lucide-react"
import { Highlight } from "@/components/highlight"
import { RoleTitle } from "@/components/roles-table"
import { Badge } from "@/components/ui/badge"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { count, day, safeUrl } from "@/lib/format"
import { companyStatus, type CompanyRoles } from "@/lib/hiring"

export function CompaniesList({ companies, terms, open, onCompany }: { companies: CompanyRoles[]; terms: string[][]; open: boolean; onCompany: (name: string) => void }) {
  return (
    <ul className="divide-y overflow-hidden rounded-xl border">
      {companies.map(({ company: c, roles }) => {
        const board = safeUrl(c.board_url)
        return (
          <li key={c.name}>
            <Collapsible defaultOpen={open} className="px-4 py-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <h3 className="font-medium">
                  <button type="button" aria-haspopup="dialog" title={`About ${c.name}`} onClick={() => onCompany(c.name)} className="cursor-pointer text-left underline-offset-4 hover:underline"><Highlight text={c.name} terms={terms} /></button>
                </h3>
                <span className="text-sm text-muted-foreground">
                  {companyStatus(c)}
                  {board && c.status === "resolved" && c.source !== "feed" && <> (<a href={board} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">open it</a>)</>}
                </span>
                {roles.length ? (
                  <CollapsibleTrigger className="group ml-auto inline-flex cursor-pointer items-center gap-1 rounded px-1 font-mono text-sm text-primary focus-visible:outline-2">
                    {count(roles.length, "role")}<ChevronRightIcon className="size-4 transition-transform group-aria-expanded:rotate-90" />
                  </CollapsibleTrigger>
                ) : <Badge variant="outline" className="ml-auto text-muted-foreground">No open roles</Badge>}
              </div>
              <CollapsibleContent>
                <ul className="mt-3 space-y-2 text-sm">
                  {roles.map((r) => (
                    <li key={r.id}>
                      <RoleTitle role={r} terms={terms} />{" "}
                      <span className="text-muted-foreground">{[r.location, r.kind, r.posted && `posted ${day(r.posted)}`].filter(Boolean).join(" · ")}</span>
                    </li>
                  ))}
                </ul>
              </CollapsibleContent>
            </Collapsible>
          </li>
        )
      })}
    </ul>
  )
}
