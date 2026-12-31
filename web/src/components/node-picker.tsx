import { useState } from "react"
import { ChevronDownIcon } from "lucide-react"
import { cn } from "cn"
import { Button } from "@/components/ui/button"
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import type { Graph, NodeKind } from "@/lib/graph"
import { fold } from "@/lib/search"

const GROUPS: [NodeKind, string][] = [["company", "Companies"], ["funder", "Funders"], ["topic", "Topics"]]

/** Choose one node of the map by name. */
export function NodePicker({ label, graph, value, onChange }: { label: string; graph: Graph; value?: string; onChange: (id: string) => void }) {
  const [open, setOpen] = useState(false)
  const nodes = [...graph.values()].sort((a, b) => a.name.localeCompare(b.name))
  const chosen = value ? graph.get(value) : undefined
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger aria-label={`${label}: ${chosen?.name ?? "choose"}`} render={<Button variant="outline" className={cn("w-52 max-w-full justify-between", chosen && "border-primary! text-primary")} />}>
        <span className="truncate">{chosen?.name ?? label}</span><ChevronDownIcon className="opacity-60" />
      </PopoverTrigger>
      <PopoverContent align="start" className="w-72 gap-0 p-0">
        <Command filter={(_, typed, keywords) => (fold(keywords?.[0] ?? "").includes(fold(typed.trim())) ? 1 : 0)}>
          <CommandInput placeholder="Find a company, funder or topic" aria-label={label} />
          <CommandList aria-label={label}>
            <CommandEmpty>Not on the map.</CommandEmpty>
            {GROUPS.map(([kind, title]) => (
              <CommandGroup key={kind} heading={title}>
                {nodes.filter((n) => n.kind === kind).map((n) => (
                  <CommandItem key={n.id} value={n.id} keywords={[n.name]} onSelect={() => { onChange(n.id); setOpen(false) }}>{n.name}</CommandItem>
                ))}
              </CommandGroup>
            ))}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  )
}
