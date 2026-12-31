import { ChevronRightIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { day, num } from "@/lib/format"
import { groupChanges, type Change, type HiringData } from "@/lib/hiring"

const KINDS: [Change["change"], string][] = [["appeared", "Appeared"], ["closed", "Closed"], ["reopened", "Reopened"]]

/** One line about the last run; what changed in it opens at the side. */
export function LastRun({ data: { run, changes } }: { data: HiringData }) {
  if (!run) return <p className="text-sm text-muted-foreground">No run yet.</p>
  const groups = KINDS.map(([key, name]) => ({ key, name, ...groupChanges(changes, key) }))
  const when = `${day(run.at)} at ${run.at.slice(11, 16)}`
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
      <span>
        Updated {when}
        {run.failed > 0 && <span className="text-destructive"> · {run.failed} of {run.attempted} boards failed</span>}
      </span>
      {changes.length > 0 && (
        <Sheet>
          <SheetTrigger render={<Button variant="outline" size="sm" />}>
            {groups.filter((g) => g.total).map((g) => `${num(g.total)} ${g.name.toLowerCase()}`).join(" · ")}<ChevronRightIcon />
          </SheetTrigger>
          <SheetContent className="data-[side=right]:w-full data-[side=right]:sm:max-w-lg">
            <SheetHeader className="pr-12">
              <SheetTitle className="text-xl">What changed</SheetTitle>
              <SheetDescription>In the run of {when}.</SheetDescription>
            </SheetHeader>
            <Tabs defaultValue={groups.find((g) => g.total)?.key} className="min-h-0 flex-1 px-4 pb-4">
              <TabsList className="w-full">
                {groups.map((g) => <TabsTrigger key={g.key} value={g.key} disabled={!g.total}>{g.name} {num(g.total)}</TabsTrigger>)}
              </TabsList>
              {groups.map((g) => (
                <TabsContent key={g.key} value={g.key} className="min-h-0 overflow-y-auto">
                  <ul className="divide-y">
                    {g.companies.map((c) => (
                      <li key={c.name}>
                        <Collapsible defaultOpen={g.companies.length === 1}>
                          <CollapsibleTrigger className="group flex w-full cursor-pointer items-center gap-2 py-2.5 text-left font-medium hover:text-primary focus-visible:outline-2 focus-visible:-outline-offset-2">
                            <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground transition-transform group-aria-expanded:rotate-90" />
                            <span className="flex-1">{c.name}</span>
                            <span className="font-mono text-xs text-muted-foreground">{num(c.total)}</span>
                          </CollapsibleTrigger>
                          <CollapsibleContent>
                            <ul className="space-y-1.5 pb-3 pl-6 text-muted-foreground">
                              {c.titles.map((t) => <li key={t.title}>{t.title}{t.times > 1 && <span className="font-mono text-xs text-primary"> ×{t.times}</span>}</li>)}
                            </ul>
                          </CollapsibleContent>
                        </Collapsible>
                      </li>
                    ))}
                  </ul>
                </TabsContent>
              ))}
            </Tabs>
          </SheetContent>
        </Sheet>
      )}
    </div>
  )
}
