import { useState, type FormEvent } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { PUBLIC, api } from "@/lib/api"
import { day } from "@/lib/format"
import { PICK, type Item, type Meta } from "@/lib/research"

/** Picking an item for a writeup, and what can be done with a pick. */
export function ItemActions({ item, meta, inPicked, onChanged, onSeePicked }: {
  item: Item
  meta: Meta
  inPicked: boolean
  /** read the items again after a change */
  onChanged: () => Promise<unknown>
  onSeePicked: () => void
}) {
  const [form, setForm] = useState<"" | "pick" | "start">("")
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const p = item.pick

  const run = async (work: () => Promise<unknown>) => {
    setBusy(true)
    setError("")
    try { await work() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const change = (path: string, body: object = {}) =>
    run(async () => { await api(path, { item_id: item.item_id, ...body }); setForm(""); await onChanged() })
  const askFolder = () => run(async () => {
    setText((await api<{ folder: string }>(`/api/suggest-folder?${new URLSearchParams({ title: item.title })}`)).folder)
    setForm("start")
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    void (form === "pick" ? change("/api/pick", { why: text }) : change("/api/start", { folder: text }))
  }
  const act = (label: string, onClick: () => void, variant: "outline" | "ghost" = "ghost") =>
    <Button key={label} variant={variant} size="sm" disabled={busy} onClick={onClick}>{label}</Button>

  const buttons = !p ? [act("Pick for a writeup", () => { setText(""); setForm("pick") }, "outline")]
    : !inPicked ? [p.status === "picked" ? act("Unpick", () => change("/api/unpick")) : act("See in Picked", onSeePicked)]
    : p.status === "picked" ? [act("Start writeup", askFolder, "outline"), act("Unpick", () => change("/api/unpick"))]
    : p.status === "started" ? [
        act("Open folder", () => run(() => api("/api/open-folder", { item_id: item.item_id })), "outline"),
        act("Mark done", () => change("/api/status", { status: "done" }), "outline"), act("Drop", () => change("/api/status", { status: "dropped" }))]
    : [act("Reopen", () => change("/api/status", { status: p.folder ? "started" : "picked" }))]

  if (PUBLIC && !p) return null
  return (
    <div className="space-y-2 text-sm">
      {p && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Badge className="bg-pick text-background">{PICK[p.status]}</Badge>
          <span className="text-muted-foreground">{day(p.picked_at)}</span>
          {p.why && <span className="text-pick">“{p.why}”</span>}
          {inPicked && p.folder && <code className="font-mono text-xs break-all text-muted-foreground">{p.folder}{p.status === "started" && "/CARD.md"}</code>}
        </p>
      )}
      {PUBLIC ? null : form ? (
        <form onSubmit={submit} onKeyDown={(e) => e.key === "Escape" && setForm("")} className="flex max-w-3xl flex-wrap items-center gap-2">
          {form === "start" && meta.open_cards.length > 0 && (
            <p className="w-full text-pick">A card is already open: {meta.open_cards.map((f) => f.split("/").pop()).join(", ")}. One card at a time.</p>
          )}
          {form === "start" && <span className="font-mono text-xs text-muted-foreground">{meta.writeups_dir}/</span>}
          <Input autoFocus value={text} onChange={(e) => setText(e.target.value)} className="min-w-60 flex-1" maxLength={form === "pick" ? 300 : 61}
            {...(form === "pick" ? { placeholder: "Why this one? (optional)", "aria-label": "Why this one? (optional)" }
              : { required: true, pattern: "[a-z0-9][a-z0-9\\-]+", title: "Lower-case letters, digits and hyphens", "aria-label": "Folder name" })} />
          <Button type="submit" disabled={busy}>{form === "pick" ? "Pick" : meta.open_cards.length ? "Start anyway" : "Create folder and card"}</Button>
          <Button type="button" variant="ghost" onClick={() => setForm("")}>Cancel</Button>
        </form>
      ) : <div className="-ml-0.5 flex flex-wrap gap-2">{buttons}</div>}
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </div>
  )
}
