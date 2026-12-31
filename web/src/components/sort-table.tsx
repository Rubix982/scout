import type { ReactNode } from "react"
import { createColumnHelper, rowSortingFeature, tableFeatures, useTable } from "@tanstack/react-table"
import { ArrowDownIcon, ArrowUpIcon, ChevronsUpDownIcon } from "lucide-react"
import { cn } from "cn"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { Sort } from "@/lib/sort"

export interface Column<T> {
  key: string
  label: string
  cell: (row: T) => ReactNode
  className?: string
  title?: string
  /** first click sorts high to low; "none" for a column that does not sort */
  first?: "asc" | "desc" | "none"
}

const features = tableFeatures({ rowSortingFeature })

/** A table sorted from its headers. `rows` arrive in order: sorting covers every match, not just those on screen. */
export function SortTable<T extends object>({ rows, columns, rowKey, sort, onSort }: {
  rows: T[]
  columns: Column<T>[]
  rowKey: (row: T) => string
  sort: Sort | null
  onSort: (sort: Sort | null) => void
}) {
  const helper = createColumnHelper<typeof features, T>()
  const sorting = sort ? [{ id: sort.key, desc: sort.desc }] : []
  const table = useTable({
    features, data: rows, manualSorting: true, enableMultiSort: false, getRowId: rowKey, state: { sorting },
    columns: columns.map((c) => helper.accessor((): unknown => "", { id: c.key, header: c.label, sortDescFirst: c.first === "desc", enableSorting: c.first !== "none" })),
    onSortingChange: (change) => {
      const [next] = typeof change === "function" ? change(sorting) : change
      onSort(next ? { key: next.id, desc: next.desc } : null)
    },
  })
  const of = (id: string) => columns.find((c) => c.key === id)!
  return (
    <div className="overflow-hidden rounded-xl border">
      <Table className="table-fixed">
        <TableHeader className="bg-card">
          {table.getHeaderGroups().map((group) => (
            <TableRow key={group.id} className="hover:bg-transparent">
              {group.headers.map(({ id, column }) => {
                const c = of(id), dir = column.getIsSorted()
                const Icon = dir === "asc" ? ArrowUpIcon : dir === "desc" ? ArrowDownIcon : ChevronsUpDownIcon
                if (c.first === "none") return <TableHead key={id} title={c.title} className={cn("px-3 text-muted-foreground", c.className)}>{c.label}</TableHead>
                return (
                  <TableHead key={id} className={cn("px-3", c.className)} aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none"}>
                    <button type="button" title={c.title} onClick={column.getToggleSortingHandler()}
                      className={cn("-mx-1 inline-flex cursor-pointer items-center gap-1 rounded px-1 text-muted-foreground hover:text-foreground focus-visible:outline-2", dir && "text-foreground")}>
                      {c.label}<Icon className={cn("size-3.5", !dir && "opacity-50")} />
                    </button>
                  </TableHead>
                )
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id}>
              {columns.map((c) => <TableCell key={c.key} className={cn("px-3 py-2.5 align-top break-words whitespace-normal", c.className)}>{c.cell(row.original)}</TableCell>)}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}
