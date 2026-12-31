/* Hiring and funding as one graph: funder - company - topic. What is drawn, and how two nodes connect. */

import type { Backers, HiringData } from "./hiring"

export type NodeKind = "funder" | "company" | "topic"
export interface GraphNode {
  /** "f:accel", "c:Goodfire", "t:safety" */
  id: string
  kind: NodeKind
  name: string
  /** open roles, for a company */
  roles: number
  /** the companies of a funder or topic; the funders and topics of a company */
  near: string[]
}
export type Graph = Map<string, GraphNode>
export interface Link { company: string; other: string }

/** The address bar's keys: nodes opened, the node lit, the two ends of a route, and whether every match is drawn. */
export const MAP_KEYS = ["open", "at", "from", "to", "matches"]
export const companyId = (name: string) => `c:${name}`

/** Companies with an open role and a known funder or topic, and what they link to. */
export function buildGraph(hiring: HiringData, backers: Backers): Graph {
  const graph: Graph = new Map()
  const others = new Map<string, GraphNode>([
    ...backers.funders.map((f) => [`f:${f.id}`, { id: `f:${f.id}`, kind: "funder", name: f.name, roles: 0, near: [] }] as [string, GraphNode]),
    ...backers.topics.map((t) => [`t:${t.key}`, { id: `t:${t.key}`, kind: "topic", name: t.label, roles: 0, near: [] }] as [string, GraphNode]),
  ])
  for (const c of hiring.companies) {
    const known = backers.companies[c.name]
    if (!c.roles.length || !known) continue
    const near = [...known.funders.map((f) => `f:${f}`), ...known.topics.map((t) => `t:${t}`)].filter((id) => others.has(id))
    if (!near.length) continue
    const id = companyId(c.name)
    graph.set(id, { id, kind: "company", name: c.name, roles: c.roles.length, near })
    for (const o of near) others.get(o)!.near.push(id)
  }
  for (const [id, o] of others) if (o.near.length) graph.set(id, o)
  return graph
}

const funders = (n: GraphNode) => n.near.filter((id) => id.startsWith("f:")).length

/** What is drawn: funders, topics and shared companies, and whatever was asked for. */
export function drawn(graph: Graph, asked: { open: string[]; at?: string; also: Iterable<string> }): Set<string> {
  const ids = new Set<string>()
  for (const n of graph.values()) if (n.kind !== "company" || funders(n) > 1) ids.add(n.id)
  for (const id of asked.open) for (const c of graph.get(id)?.near ?? []) ids.add(c)
  for (const id of [asked.at ?? "", ...asked.also]) if (graph.has(id)) ids.add(id)
  return ids
}

export const links = (graph: Graph, ids: Set<string>): Link[] =>
  [...ids].flatMap((id) => {
    const n = graph.get(id)!
    return n.kind === "company" ? n.near.filter((o) => ids.has(o)).map((other) => ({ company: id, other })) : []
  })

/** Every shortest route from one node to another; those through funders come before those through topics. */
export function routes(graph: Graph, from: string, to: string, most = 200): string[][] {
  if (from === to || !graph.has(from) || !graph.has(to)) return []
  const far = new Map([[to, 0]])   // steps left to `to`
  for (const queue = [to]; queue.length && !far.has(from);) {
    const id = queue.shift()!
    for (const next of graph.get(id)!.near) if (!far.has(next)) { far.set(next, far.get(id)! + 1); queue.push(next) }
  }
  if (!far.has(from)) return []
  const found: string[][] = []
  const walk = (path: string[]) => {
    if (found.length >= most) return
    const id = path.at(-1)!
    if (id === to) { found.push(path); return }
    for (const next of graph.get(id)!.near) if (far.get(next) === far.get(id)! - 1) walk([...path, next])
  }
  walk([from])
  const topics = (path: string[]) => path.filter((id) => id.startsWith("t:")).length
  return found.sort((a, b) => topics(a) - topics(b))
}

/** "Anthropic is funded by Menlo Ventures, which funds Goodfire" */
export function inWords(graph: Graph, path: string[]): string {
  const nodes = path.map((id) => graph.get(id)!)
  return nodes.slice(1).reduce((text, n, i) => {
    const before = nodes[i]
    const verb = before.kind === "funder" ? "funds" : before.kind === "topic" ? "is worked on by" : n.kind === "funder" ? "is funded by" : "works on"
    return `${text}${i ? ", which" : ""} ${verb} ${n.name}`
  }, nodes[0].name)
}
