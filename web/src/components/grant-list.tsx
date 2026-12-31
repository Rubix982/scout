import { Out } from "@/components/list-parts"
import { money, safeUrl } from "@/lib/format"
import type { FunderName, Grant } from "@/lib/funding"

/** Who gave what. Each line opens the funder's page for it, else the funder's whole list. */
export function GrantList({ grants, funders }: { grants: Grant[]; funders: FunderName[] }) {
  return (
    <ul className="divide-y rounded-lg border">
      {grants.map((g, i) => {
        const f = funders.find((x) => x.id === g.funder)
        const url = safeUrl(g.url) ?? safeUrl(f?.url), name = f?.name ?? g.funder
        const about = [g.round, g.year && !g.round?.includes(String(g.year)) && g.year, g.amount_usd ? money(g.amount_usd) : g.amount_text].filter(Boolean).join(" · ")
        return (
          <li key={i} className="px-3 py-2">
            <div className="flex justify-between gap-3">
              {url ? <Out href={url}>{name}</Out> : <span>{name}</span>}
              <span className="text-right text-muted-foreground">{about}</span>
            </div>
            {g.purpose && <p className="mt-1 line-clamp-3 text-muted-foreground" title={g.purpose}>{g.purpose}</p>}
            {!g.listed && <p className="mt-1 text-muted-foreground italic">No longer on its portfolio page</p>}
          </li>
        )
      })}
    </ul>
  )
}
