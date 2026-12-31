import { Highlight } from "@/components/highlight"
import { SortTable, type Column } from "@/components/sort-table"
import { day, safeUrl } from "@/lib/format"
import type { Role } from "@/lib/hiring"
import type { Sort } from "@/lib/sort"

export function RoleTitle({ role, terms }: { role: Role; terms: string[][] }) {
  const url = safeUrl(role.url)
  const text = <Highlight text={role.title} terms={terms} />
  return url
    ? <a href={url} target="_blank" rel="noopener noreferrer" className="font-medium underline-offset-4 hover:underline">{text}</a>
    : <span className="font-medium">{text}</span>
}

export function RolesTable({ roles, terms, sort, onSort, onCompany }: {
  roles: Role[]
  terms: string[][]
  sort: Sort | null
  onSort: (sort: Sort | null) => void
  onCompany: (name: string) => void
}) {
  const company = (r: Role) => (
    <button type="button" aria-haspopup="dialog" title={`About ${r.company}`} onClick={() => onCompany(r.company)}
      className="cursor-pointer text-left text-primary underline-offset-4 hover:underline"><Highlight text={r.company} terms={terms} /></button>
  )
  // on a phone only the role and its date keep a column; the rest moves under the title
  const columns: Column<Role>[] = [
    { key: "title", label: "Role", className: "md:w-[38%]", cell: (r) => (
      <>
        <RoleTitle role={r} terms={terms} />
        <div className="mt-1 text-muted-foreground md:hidden">{company(r)}<Highlight text={["", r.location, r.kind].filter((t, i) => !i || t).join(" · ")} terms={terms} /></div>
      </>
    ) },
    { key: "company", label: "Company", className: "hidden md:table-cell md:w-[16%]", cell: company },
    { key: "location", label: "Where", className: "hidden md:table-cell md:w-[19%]",
      cell: (r) => (r.location ? <Highlight text={r.location} terms={terms} /> : <span className="text-muted-foreground">Not stated</span>) },
    { key: "kind", label: "Kind and level", title: "Kind and level are read from each role's title", className: "hidden md:table-cell md:w-[16%]",
      cell: (r) => <><Highlight text={r.kind} terms={terms} />{r.level !== "Not stated" && <div className="text-muted-foreground">{r.level}</div>}</> },
    { key: "posted", label: "Posted", first: "desc", className: "w-28",
      cell: (r) => <span className="font-mono text-xs whitespace-nowrap text-muted-foreground">{r.posted ? day(r.posted) : "No date"}</span> },
  ]
  return <SortTable rows={roles} columns={columns} rowKey={(r) => r.id} sort={sort} onSort={onSort} />
}
