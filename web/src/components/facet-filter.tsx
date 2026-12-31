import { CheckIcon, ChevronDownIcon } from "lucide-react"
import { cn } from "cn"
import { Button } from "@/components/ui/button"
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { toggle, type Option } from "@/lib/facets"
import { fold } from "@/lib/search"

/** The button every filter opens from: its name, or what is chosen in it. */
export function FilterTrigger({ label, names }: { label: string; names: string[] }) {
  return (
    <PopoverTrigger
      render={<Button variant="outline" size="lg" className={cn("w-full justify-between", names.length && "border-primary! text-primary")} />}
    >
      <span className="truncate">{names.length === 1 ? names[0] : names.length ? `${label}: ${names.length}` : label}</span>
      <ChevronDownIcon className="opacity-60" />
    </PopoverTrigger>
  )
}

/** One filter: a button that opens a searchable list where several choices can be ticked. */
export function FacetFilter({ label, options, chosen = [], onChange }: {
  label: string
  options: Option[]
  chosen?: string[]
  onChange: (values: string[]) => void
}) {
  const names = options.filter((o) => chosen.includes(o.value)).map((o) => o.label)
  return (
    <Popover>
      <FilterTrigger label={label} names={names} />
      <PopoverContent align="start" className="w-72 gap-0 p-0">
        <Command filter={(_, typed, keywords) => (fold(keywords?.[0] ?? "").includes(fold(typed.trim())) ? 1 : 0)}>
          {options.length > 7 && <CommandInput placeholder={`Find in ${label.toLowerCase()}`} aria-label={`Find in ${label.toLowerCase()}`} />}
          <CommandList aria-label={label}>
            <CommandEmpty>No such choice.</CommandEmpty>
            <CommandGroup>
              {options.map((o) => {
                const on = chosen.includes(o.value)
                return (
                  // CommandItem draws its own tick at the far end; the count goes there instead
                  <CommandItem key={o.value} value={o.value} keywords={[o.label]} onSelect={() => onChange(toggle(chosen, o.value))} className="[&>svg]:hidden">
                    <span className={cn("flex size-4 shrink-0 items-center justify-center rounded-[4px] border border-input", on && "border-primary bg-primary")}>
                      {on && <CheckIcon className="size-3 text-primary-foreground!" />}
                    </span>
                    <span className="min-w-0 flex-1 truncate">{o.label}{on && <span className="sr-only"> (chosen)</span>}</span>
                    <span className="font-mono text-xs text-muted-foreground tabular-nums">{o.count}</span>
                  </CommandItem>
                )
              })}
            </CommandGroup>
          </CommandList>
          {chosen.length > 0 && (
            <Button variant="ghost" className="mt-1 w-full border-t-border" onClick={() => onChange([])}>Clear {label.toLowerCase()}</Button>
          )}
        </Command>
      </PopoverContent>
    </Popover>
  )
}
