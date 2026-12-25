/**
 * Внутренние размеры помещений: по граням стен, как их меряют рулеткой и пишут в документах.
 * Повторяет dim_chains с сервера (apps/api/app/generator/plan/measure.py), поэтому числа в
 * редакторе и на листе «Обмерный план» одинаковые.
 */
import { along, dist, distToSegment, insetPolygon, polygonArea, roomInsets, scaleModel } from "."
import type { Model, Pt, Room, Wall } from "./types"

/** Округление размеров на чертеже, мм. */
const ROUND = 5
const MIN_EDGE = 100

/** round() из Python: половина уходит к чётному, иначе числа разойдутся с листом. */
function round5(v: number): number {
  const x = v / ROUND
  const f = Math.floor(x)
  const up = x - f > 0.5 || (x - f === 0.5 && f % 2 !== 0)
  return ROUND * (up ? f + 1 : f)
}

export type InnerChain = {
  roomId: string
  /** Номера рёбер контура помещения, из которых собрана сторона. */
  edges: number[]
  a: Pt
  b: Pt
  /** Нормаль внутрь помещения. */
  inward: Pt
  /** Отметки от a: углы и края проёмов, мм. */
  marks: number[]
  wallIds: string[]
}

const innerOf = (room: Room, m: Model) => insetPolygon(room.polygon, roomInsets(room, m.walls))
const sideOf = (inner: Pt[], edges: number[]): [Pt, Pt] => [
  inner[edges[0]],
  inner[(edges[edges.length - 1] + 1) % inner.length],
]

/**
 * Рёбра комнаты, собранные в стороны (_sides на сервере). Узел перегородки, которая примыкает к
 * стене с другой стороны, делит ребро контура, но внутри комнаты стена ровная, и размер один.
 */
function sides(poly: Pt[], insets: number[], on: Wall[][]): number[][] {
  const n = poly.length
  const straight = (i: number) => {
    const h = (i - 1 + n) % n
    const [o, p, q] = [poly[h], poly[i], poly[(i + 1) % n]]
    const [ax, ay, bx, by] = [p.x - o.x, p.y - o.y, q.x - p.x, q.y - p.y]
    const size = Math.hypot(ax, ay) * Math.hypot(bx, by)
    return (
      size > 0 &&
      Math.abs(ax * by - ay * bx) <= 0.005 * size &&
      ax * bx + ay * by > 0 &&
      Math.abs(insets[h] - insets[i]) < 0.5 &&
      on[h].length > 0 === on[i].length > 0
    )
  }
  const all = poly.map((_, i) => i)
  const corners = all.filter((i) => !straight(i))
  if (!corners.length) return all.map((i) => [i])
  return corners.map((c, k) => {
    const count = (corners[(k + 1) % corners.length] - c + n) % n || n
    return Array.from({ length: count }, (_, d) => (c + d) % n)
  })
}

function roomChains(m: Model, room: Room): InnerChain[] {
  const poly = room.polygon
  const n = poly.length
  const inner = innerOf(room, m)
  const on = poly.map((p, i) => {
    const q = poly[(i + 1) % n]
    return m.walls.filter(
      (w) => distToSegment(p, w.start, w.end) <= 20 && distToSegment(q, w.start, w.end) <= 20,
    )
  })
  const sign = polygonArea(poly) > 0 ? 1 : -1
  return sides(poly, roomInsets(room, m.walls), on).flatMap((edges) => {
    const [a, b] = sideOf(inner, edges)
    const L = dist(a, b)
    const wallIds = [...new Set(edges.flatMap((i) => on[i].map((w) => w.id)))]
    if (L < MIN_EDGE || !wallIds.length) return []
    const u = { x: (b.x - a.x) / L, y: (b.y - a.y) / L }
    const raw = [0, L]
    for (const o of m.openings) {
      const w = wallIds.includes(o.wall_id) && m.walls.find((x) => x.id === o.wall_id)
      if (!w) continue
      for (const t of [o.offset, o.offset + o.width]) {
        const c = along(w, t)
        const s = (c.x - a.x) * u.x + (c.y - a.y) * u.y
        if (s > 0 && s < L) raw.push(s)
      }
    }
    const [p, q] = [poly[edges[0]], poly[(edges[0] + 1) % n]]
    const e = dist(p, q) || 1
    const inward = { x: (-(q.y - p.y) / e) * sign, y: ((q.x - p.x) / e) * sign }
    const marks = [...new Set(raw.map(round5))].sort((x, y) => x - y)
    return [{ roomId: room.id, edges, a, b, inward, marks, wallIds }]
  })
}

/** Цепочки размеров по всем сторонам помещений, вдоль которых есть стена. */
export const innerChains = (m: Model): InnerChain[] => m.rooms.flatMap((r) => roomChains(m, r))

/** Без повторов: у прямоугольной комнаты один и тот же размер не нужен у двух стен сразу. */
export function visibleChains(chains: InnerChain[]): InnerChain[] {
  const total = (c: InnerChain) => c.marks[c.marks.length - 1]
  const parallel = (x: InnerChain, y: InnerChain) =>
    Math.abs(x.inward.x * y.inward.y - x.inward.y * y.inward.x) < 0.01
  const shown: InnerChain[] = []
  for (const c of [...chains].sort((x, y) => y.marks.length - x.marks.length)) {
    const repeat = shown.some(
      (s) => s.roomId === c.roomId && total(s) === total(c) && parallel(s, c),
    )
    if (c.marks.length > 2 || !repeat) shown.push(c)
  }
  return shown
}

export type InnerSpan = { roomId: string; roomName: string; edges: number[]; length: number }

/** Самый длинный внутренний размер вдоль стены. null: рядом со стеной нет помещения. */
export function innerSpan(m: Model, wallId: string): InnerSpan | null {
  const best = innerChains(m)
    .filter((c) => c.wallIds.includes(wallId))
    .sort((x, y) => dist(y.a, y.b) - dist(x.a, x.b))[0]
  if (!best) return null
  return {
    roomId: best.roomId,
    roomName: m.rooms.find((r) => r.id === best.roomId)?.name ?? "",
    edges: best.edges,
    length: Math.round(dist(best.a, best.b)),
  }
}

/**
 * Масштаб всего плана, чтобы внутренний размер вдоль стены стал равен length. Толщина нарисованных
 * стен при этом не меняется, поэтому коэффициент подбираем за несколько шагов.
 */
export function scaleByInner(m: Model, wallId: string, length: number): Model {
  const wall = m.walls.find((w) => w.id === wallId)
  const span = innerSpan(m, wallId)
  if (!wall || !span || length <= 0) return m
  const old = m.rooms.find((r) => r.id === span.roomId)!.polygon
  const axis = dist(...sideOf(old, span.edges))
  // начинаем с пропорции и дальше добираем недостающие миллиметры
  let k = length / span.length - (length - span.length) / axis
  let best = { model: m, miss: Math.abs(span.length - length) }
  let now = span.length
  for (let i = 0; i < 20 && best.miss > 0; i++) {
    k += (length - now) / axis
    const model = scaleModel(m, k, wall.start)
    const room = model.rooms.find((r) => r.id === span.roomId)!
    now = Math.round(dist(...sideOf(innerOf(room, model), span.edges)))
    const miss = Math.abs(now - length)
    if (miss < best.miss) best = { model, miss }
  }
  return best.model
}
