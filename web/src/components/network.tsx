import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react"
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type Simulation } from "d3-force"
import { MaximizeIcon, MinusIcon, PlusIcon } from "lucide-react"
import { cn } from "cn"
import { Button } from "@/components/ui/button"
import { count } from "@/lib/format"
import type { Graph, GraphNode, Link } from "@/lib/graph"

interface Body { id: string; x: number; y: number; vx?: number; vy?: number; fx?: number | null; fy?: number | null; r: number; kind: GraphNode["kind"] }
type Sim = Simulation<Body, { source: string | Body; target: string | Body }>

const radius = (n: GraphNode) => (n.kind === "company" ? 6 + Math.sqrt(n.roles) * 1.5 : n.kind === "funder" ? 15 : 17)
const COLOUR = { funder: "var(--funder)", company: "var(--primary)", topic: "var(--topic)" }
/** Room around the drawing for the names, in pixels. */
const EDGE = { x: 90, top: 36, bottom: 60 }

/** The graph, drawn. Positions are written straight to the page while things move; React draws only what is there. */
export function Network({ graph, ids, links, open, at, lit, dim, onNode, onClear }: {
  graph: Graph
  ids: Set<string>
  links: Link[]
  open: string[]
  at?: string
  /** when given, everything else fades */
  lit: Set<string> | null
  dim: (id: string) => boolean
  onNode: (node: GraphNode) => void
  onClear: () => void
}) {
  const box = useRef<HTMLDivElement>(null), stage = useRef<SVGGElement>(null)
  const nodeEls = useRef(new Map<string, SVGGElement>()), linkEls = useRef(new Map<string, SVGLineElement>())
  const bodies = useRef(new Map<string, Body>()), sim = useRef<Sim | null>(null)
  const view = useRef({ x: 0, y: 0, k: 1, held: false })   // held: moved by hand, so no longer fitted
  const drag = useRef<{ id: string | null; x: number; y: number; moved: boolean } | null>(null)
  const names = useRef<{ id: string; r: number; wide: number }[]>([])   // most important first
  const [hover, setHover] = useState<string | null>(null)
  const nodes = useMemo(() => [...ids].map((id) => graph.get(id)!), [graph, ids])
  const shape = nodes.map((n) => n.id).sort().join("|")

  const place = useCallback(() => {
    const { width, height } = box.current!.getBoundingClientRect()
    const all = [...bodies.current.values()]
    if (!view.current.held && all.length && width) {
      const x0 = Math.min(...all.map((b) => b.x - b.r)), x1 = Math.max(...all.map((b) => b.x + b.r))
      const y0 = Math.min(...all.map((b) => b.y - b.r)), y1 = Math.max(...all.map((b) => b.y + b.r))
      const edge = Math.min(EDGE.x, width * 0.12)
      const k = Math.min(1.3, (width - 2 * edge) / (x1 - x0), (height - EDGE.top - EDGE.bottom) / (y1 - y0))
      Object.assign(view.current, { k, x: width / 2 - (k * (x0 + x1)) / 2, y: EDGE.top + (height - EDGE.top - EDGE.bottom) / 2 - (k * (y0 + y1)) / 2 })
    }
    const { x, y, k } = view.current
    stage.current!.setAttribute("transform", `translate(${x},${y}) scale(${k})`)
    stage.current!.style.setProperty("--k", String(k))
    for (const b of all) nodeEls.current.get(b.id)?.setAttribute("transform", `translate(${b.x},${b.y})`)
    // a name is shown where there is room for it, on screen, clear of names that matter more and of
    // nodes; a funder's or topic's name may cover a company, which is small and has many neighbours
    const taken = all.map((b) => { const r = b.r * k; return { small: b.kind === "company", at: [b.x * k - r, b.y * k - r, b.x * k + r, b.y * k + r] } })
    for (const { id, r, wide } of names.current) {
      const b = bodies.current.get(id), el = nodeEls.current.get(id)?.querySelector<SVGTextElement>("[data-name]")
      if (!b || !el) continue
      const top = (b.y + r) * k + 3, box = [b.x * k - wide / 2, top, b.x * k + wide / 2, top + 14]
      const free = id === names.current[0].id || !taken.some(({ small, at: t }) => !(small && b.kind !== "company") && t[0] < box[2] && t[2] > box[0] && t[1] < box[3] && t[3] > box[1])
      if (free) taken.push({ small: false, at: box })
      el.style.visibility = free ? "" : "hidden"
    }
    for (const [key, el] of linkEls.current) {
      const [a, b] = key.split("|").map((id) => bodies.current.get(id))
      if (a && b) { el.setAttribute("x1", `${a.x}`); el.setAttribute("y1", `${a.y}`); el.setAttribute("x2", `${b.x}`); el.setAttribute("y2", `${b.y}`) }
    }
  }, [])

  // the first layout is worked out before it is drawn; later ones move from where things are
  useLayoutEffect(() => {
    const first = !bodies.current.size, old = bodies.current
    const { width, height } = box.current!.getBoundingClientRect()
    const wide = Math.min(2.2, Math.max(0.6, width / height))
    bodies.current = new Map(nodes.map((n, i) => {
      const kept = old.get(n.id)
      if (kept) return [n.id, kept]
      const from = first ? undefined : n.near.map((id) => old.get(id)).find(Boolean)
      const turn = i * 2.4   // spread around the node it comes from
      const side = n.kind === "funder" ? -160 : n.kind === "topic" ? 260 : 0
      return [n.id, { id: n.id, kind: n.kind, r: radius(n), x: (from?.x ?? side) + 40 * Math.cos(turn), y: (from?.y ?? 0) + 40 * Math.sin(turn) }]
    }))
    const degree = new Map<string, number>()
    for (const l of links) for (const id of [l.company, l.other]) degree.set(id, (degree.get(id) ?? 0) + 1)
    const s: Sim = forceSimulation([...bodies.current.values()])
      .force("link", forceLink<Body, { source: string | Body; target: string | Body }>(links.map((l) => ({ source: l.company, target: l.other }))).id((b) => b.id)
        .distance((l) => ((l.target as Body).kind === "topic" ? 130 : 75) + (l.source as Body).r)
        .strength((l) => ((l.target as Body).kind === "topic" ? 0.08 : 1 / Math.min(degree.get((l.source as Body).id)!, degree.get((l.target as Body).id)!))))
      .force("push", forceManyBody<Body>().strength((b) => (b.kind === "company" ? -190 : -420)).distanceMax(500))
      .force("apart", forceCollide<Body>((b) => b.r + 16))
      .force("x", forceX<Body>((b) => (b.kind === "topic" ? 180 * wide : b.kind === "funder" ? -60 * wide : 0)).strength(0.05))
      .force("y", forceY<Body>(0).strength(0.05 * wide))
      .stop()
    sim.current = s
    if (first || matchMedia("(prefers-reduced-motion: reduce)").matches) s.tick(300)
    else s.on("tick", place).alpha(0.7).restart()
    place()
    return () => void s.stop()
    // `shape` stands for nodes and links: the same ones in a new array must not restart the movement
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shape, place])

  const zoom = useCallback((by: number, px?: number, py?: number) => {
    const v = view.current, { width, height } = box.current!.getBoundingClientRect()
    const k = Math.min(4, Math.max(0.2, v.k * by)), cx = px ?? width / 2, cy = py ?? height / 2
    Object.assign(v, { x: cx - ((cx - v.x) * k) / v.k, y: cy - ((cy - v.y) * k) / v.k, k, held: true })
    place()
  }, [place])

  useEffect(() => {
    const watch = new ResizeObserver(place)
    watch.observe(box.current!)
    // a pinch, or Ctrl or Command with the wheel; a plain wheel still scrolls the page
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return
      e.preventDefault()
      const r = el.getBoundingClientRect()
      zoom(Math.exp(-e.deltaY * 0.005), e.clientX - r.left, e.clientY - r.top)
    }
    const el = box.current!
    el.addEventListener("wheel", wheel, { passive: false })
    return () => { watch.disconnect(); el.removeEventListener("wheel", wheel) }
  }, [place, zoom])

  const down = (id: string | null) => (e: PointerEvent<SVGElement>) => {
    if (e.button) return
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { id, x: e.clientX, y: e.clientY, moved: false }
  }
  const move = (e: PointerEvent) => {
    const d = drag.current
    if (!d) return
    const dx = e.clientX - d.x, dy = e.clientY - d.y
    if (!d.moved && Math.hypot(dx, dy) < 4) return
    Object.assign(d, { x: e.clientX, y: e.clientY, moved: true })
    const v = view.current
    v.held = true
    const body = d.id ? bodies.current.get(d.id) : null
    if (body) {
      body.fx = (body.fx ?? body.x) + dx / v.k
      body.fy = (body.fy ?? body.y) + dy / v.k
      sim.current?.on("tick", place).alphaTarget(0.2).restart()
    } else { v.x += dx; v.y += dy; place() }
  }
  /** Whether it was a click, not a drag. */
  const up = () => {
    const d = drag.current
    drag.current = null
    const body = d?.id ? bodies.current.get(d.id) : null
    if (body) { body.fx = body.fy = null; sim.current?.alphaTarget(0) }
    return !!d && !d.moved
  }

  const around = hover && graph.has(hover) && ids.has(hover) ? new Set([hover, ...graph.get(hover)!.near]) : lit
  const faded = (id: string) => (around ? !around.has(id) : dim(id))
  // whose name wins a place: the one pointed at, then lit ones, then funders and topics, then the largest
  const rank = (n: GraphNode) => (n.id === hover ? 4e6 : n.id === at ? 3e6 : 0) + (faded(n.id) ? 0 : 1e6) + (n.kind === "company" ? n.roles : 1e5 + n.near.length)
  useLayoutEffect(() => {
    names.current = nodes.map((n) => ({ n, rank: rank(n) })).sort((a, b) => b.rank - a.rank).map(({ n }) => ({ id: n.id, r: radius(n), wide: n.name.length * 6.7 + 6 }))
    place()
  })

  return (
    <div ref={box} className="relative h-[68vh] min-h-96 overflow-hidden rounded-xl border bg-card/40">
      <svg className="size-full cursor-grab touch-pan-y select-none active:cursor-grabbing" role="group" aria-label="Map of funders, companies and topics"
        onPointerDown={down(null)} onPointerMove={move} onPointerUp={() => up() && onClear()} onPointerCancel={up}>
        <g ref={stage}>
          {links.map((l) => {
            const key = `${l.company}|${l.other}`, on = !!around?.has(l.company) && around.has(l.other)
            return <line key={key} ref={(el) => { if (el) linkEls.current.set(key, el); else linkEls.current.delete(key) }}
              vectorEffect="non-scaling-stroke" strokeWidth={on ? 2 : 1} strokeDasharray={l.other.startsWith("t:") ? "3 4" : undefined}
              stroke={on ? COLOUR[l.other.startsWith("t:") ? "topic" : "funder"] : "var(--input)"}
              className={cn("transition-opacity", !on && (faded(l.company) || faded(l.other)) && "opacity-20")} />
          })}
          {nodes.map((n) => {
            const r = radius(n), more = n.kind === "company" ? 0 : n.near.filter((c) => !ids.has(c)).length
            const isOpen = open.includes(n.id)
            const label = n.kind === "company" ? `${n.name}, ${count(n.roles, "open role")}` : `${n.name}, ${n.kind}, ${count(n.near.length, "company", "companies")}`
            return (
              <g key={n.id} ref={(el) => { if (el) nodeEls.current.set(n.id, el); else nodeEls.current.delete(n.id) }}
                role="button" tabIndex={0} aria-label={label} aria-expanded={n.kind === "company" ? undefined : isOpen} aria-pressed={n.kind === "company" ? n.id === at : undefined}
                data-node={n.id} style={{ color: COLOUR[n.kind] }}
                className={cn("group cursor-pointer touch-none outline-none transition-opacity", faded(n.id) && "opacity-20")}
                onPointerDown={down(n.id)} onPointerMove={move} onPointerCancel={up}
                onPointerUp={(e) => { e.stopPropagation(); if (up()) onNode(n) }}
                onPointerEnter={() => !drag.current && setHover(n.id)} onPointerLeave={() => setHover(null)}
                onFocus={(e) => e.currentTarget.matches(":focus-visible") && setHover(n.id)} onBlur={() => setHover(null)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onNode(n) } }}>
                <title>{label}</title>
                <Shape kind={n.kind} r={r + 5} className={cn("fill-none stroke-current stroke-2 opacity-0 group-focus-visible:opacity-100", n.id === at && "opacity-70")} />
                <Shape kind={n.kind} r={r} className={cn("stroke-current stroke-[1.5]", more ? "fill-background" : "fill-[color-mix(in_oklab,currentColor_65%,var(--background))]")} />
                {more > 0 && <text textAnchor="middle" dominantBaseline="central" className="pointer-events-none fill-current font-mono text-[11px]">+{more}</text>}
                <text data-name y={r} dy="1.25em" textAnchor="middle" style={{ fontSize: "calc(12px / var(--k, 1))" }}
                  className={cn("pointer-events-none fill-foreground stroke-background stroke-[3px] [paint-order:stroke] [stroke-linejoin:round]", n.kind !== "company" && "fill-current font-medium")}>{n.name}</text>
              </g>
            )
          })}
        </g>
      </svg>
      <div className="absolute right-3 bottom-3 flex gap-1">
        <Button variant="outline" size="icon" aria-label="Zoom in" onClick={() => zoom(1.3)}><PlusIcon /></Button>
        <Button variant="outline" size="icon" aria-label="Zoom out" onClick={() => zoom(1 / 1.3)}><MinusIcon /></Button>
        <Button variant="outline" size="icon" aria-label="Fit the map in view" onClick={() => { view.current.held = false; place() }}><MaximizeIcon /></Button>
      </div>
    </div>
  )
}

export function Shape({ kind, r, className }: { kind: GraphNode["kind"]; r: number; className?: string }) {
  if (kind === "company") return <circle r={r} className={className} />
  const s = kind === "topic" ? r * 0.8 : r * 0.9
  return <rect x={-s} y={-s} width={2 * s} height={2 * s} rx={3} transform={kind === "topic" ? "rotate(45)" : undefined} className={className} />
}
