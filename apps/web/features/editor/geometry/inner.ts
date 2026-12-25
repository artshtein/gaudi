/**
 * Внутренние размеры помещений: по граням стен, как их меряют рулеткой и пишут в документах.
 * Повторяет dim_chains с сервера (apps/api/app/generator/plan/measure.py), поэтому числа в
 * редакторе и на листе «Обмерный план» одинаковые.
 */
import { along, dist, distToSegment, insetPolygon, polygonArea, roomInsets, scaleModel } from "."
import type { Model, Pt, Room } from "./types"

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
  /** Номер ребра контура помещения. */
  edge: number
  a: Pt
  b: Pt
  /** Нормаль внутрь помещения. */
  inward: Pt
  /** Отметки от a: углы и края проёмов, мм. */
  marks: number[]
  wallIds: string[]
}

function edgeChain(m: Model, room: Room, inner: Pt[], i: number): InnerChain | null {
  const n = room.polygon.length
  const [p, q] = [room.polygon[i], room.polygon[(i + 1) % n]]
  const [a, b] = [inner[i], inner[(i + 1) % n]]
  const L = dist(a, b)
  if (L < MIN_EDGE) return null
  const on = m.walls.filter(
    (w) => distToSegment(p, w.start, w.end) <= 20 && distToSegment(q, w.start, w.end) <= 20,
  )
  const u = { x: (b.x - a.x) / L, y: (b.y - a.y) / L }
  const raw = [0, L]
  for (const w of on)
    for (const o of m.openings) {
      if (o.wall_id !== w.id) continue
      for (const t of [o.offset, o.offset + o.width]) {
        const c = along(w, t)
        const s = (c.x - a.x) * u.x + (c.y - a.y) * u.y
        if (s > 0 && s < L) raw.push(s)
      }
    }
  const e = dist(p, q) || 1
  const sign = polygonArea(room.polygon) > 0 ? 1 : -1
  return {
    roomId: room.id,
    edge: i,
    a,
    b,
    inward: { x: (-(q.y - p.y) / e) * sign, y: ((q.x - p.x) / e) * sign },
    marks: [...new Set(raw.map(round5))].sort((x, y) => x - y),
    wallIds: on.map((w) => w.id),
  }
}

/** Цепочки размеров по всем рёбрам помещений, вдоль которых есть стена. */
export function innerChains(m: Model): InnerChain[] {
  return m.rooms.flatMap((room) => {
    const inner = insetPolygon(room.polygon, roomInsets(room, m.walls))
    return room.polygon
      .map((_, i) => edgeChain(m, room, inner, i))
      .filter((c): c is InnerChain => !!c && c.wallIds.length > 0)
  })
}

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

export type InnerSpan = { roomId: string; roomName: string; edge: number; length: number }

/** Самый длинный внутренний размер вдоль стены. null: рядом со стеной нет помещения. */
export function innerSpan(m: Model, wallId: string): InnerSpan | null {
  const best = innerChains(m)
    .filter((c) => c.wallIds.includes(wallId))
    .sort((x, y) => dist(y.a, y.b) - dist(x.a, x.b))[0]
  if (!best) return null
  return {
    roomId: best.roomId,
    roomName: m.rooms.find((r) => r.id === best.roomId)?.name ?? "",
    edge: best.edge,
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
  const axis = dist(old[span.edge], old[(span.edge + 1) % old.length])
  // начинаем с пропорции и дальше добираем недостающие миллиметры
  let k = length / span.length - (length - span.length) / axis
  let best = { model: m, miss: Math.abs(span.length - length) }
  let now = span.length
  for (let i = 0; i < 20 && best.miss > 0; i++) {
    k += (length - now) / axis
    const model = scaleModel(m, k, wall.start)
    const room = model.rooms.find((r) => r.id === span.roomId)!
    const inner = insetPolygon(room.polygon, roomInsets(room, model.walls))
    now = Math.round(dist(inner[span.edge], inner[(span.edge + 1) % inner.length]))
    const miss = Math.abs(now - length)
    if (miss < best.miss) best = { model, miss }
  }
  return best.model
}
