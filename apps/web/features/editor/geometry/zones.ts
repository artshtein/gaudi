/**
 * Зоны: помещение, разделённое линией без стены (свободная планировка). Отдельного поля в модели
 * нет, зона это обычное помещение, а граница между зонами не лежит ни на одной стене.
 */
import {
  NODE_SNAP,
  centroid,
  dist,
  distToSegment,
  nextId,
  pointInPolygon,
  polygonArea,
  recompute,
  roomArea,
} from "."
import { ROOM_LABELS, type Model, type Pt, type Room } from "./types"

/** Меньше 1 м² сервер помещением не считает (detect_rooms). */
const MIN_ZONE_MM2 = 1_000_000
/** Вершины контура считаем лежащими на его границе с таким допуском, мм. */
const EDGE_TOL = 20

const areaOf = (p: Pt[]) => Math.abs(polygonArea(p))
const edgeDist = (p: Pt, poly: Pt[]) =>
  Math.min(...poly.map((a, i) => distToSegment(p, a, poly[(i + 1) % poly.length])))

/** Пересечение линии с контуром. first: следующая вершина после точки, last: предыдущая. */
type Hit = { t: number; p: Pt; first: number; last: number }

/** Все отрезки линии a→b внутри контура (сама линия бесконечная). */
function chords(poly: Pt[], a: Pt, b: Pt): [Hit, Hit][] {
  const L = dist(a, b)
  if (L < 1) return []
  const n = poly.length
  const u = { x: (b.x - a.x) / L, y: (b.y - a.y) / L }
  const t = (p: Pt) => (p.x - a.x) * u.x + (p.y - a.y) * u.y
  const side = (p: Pt) => (p.x - a.x) * u.y - (p.y - a.y) * u.x
  const vertex = (i: number): Hit => ({
    t: t(poly[i]),
    p: poly[i],
    first: (i + 1) % n,
    last: (i - 1 + n) % n,
  })
  const hits: Hit[] = []
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n
    const [si, sj] = [side(poly[i]), side(poly[j])]
    if (Math.abs(si) <= 0.5) hits.push(vertex(i))
    if (Math.abs(si) <= 0.5 || Math.abs(sj) <= 0.5 || si > 0 === sj > 0) continue
    const k = si / (si - sj)
    const p = {
      x: Math.round(poly[i].x + (poly[j].x - poly[i].x) * k),
      y: Math.round(poly[i].y + (poly[j].y - poly[i].y) * k),
    }
    const near = [i, j].find((v) => dist(poly[v], p) <= NODE_SNAP)
    hits.push(near == null ? { t: t(p), p, first: j, last: i } : vertex(near))
  }
  hits.sort((x, y) => x.t - y.t)
  const out: [Hit, Hit][] = []
  for (let i = 0; i + 1 < hits.length; i++) {
    const [h, g] = [hits[i], hits[i + 1]]
    if (g.t - h.t < 1) continue
    const mid = { x: (h.p.x + g.p.x) / 2, y: (h.p.y + g.p.y) / 2 }
    // отрезок по самой стене ничего не делит
    if (pointInPolygon(mid, poly) && edgeDist(mid, poly) > 1) out.push([h, g])
  }
  return out
}

/** Вершины контура от точки входа до точки выхода. */
function ring(poly: Pt[], from: Hit, to: Hit): Pt[] {
  const out = [from.p]
  for (let i = from.first, k = 0; k < poly.length; i = (i + 1) % poly.length, k++) {
    if (dist(poly[i], to.p) > 0) out.push(poly[i])
    if (i === to.last || dist(poly[i], to.p) === 0) break
  }
  out.push(to.p)
  return out
}

export type SplitResult =
  { ok: true; model: Model; newId: string; cut: [Pt, Pt] } | { ok: false; reason: "miss" | "small" }

/**
 * Делит помещение линией через точки a и b. Линия сама доходит до границ помещения. В вогнутом
 * помещении режется один отрезок: тот, что клиент провёл, остальные части контура не трогаем.
 */
export function splitRoom(m: Model, roomId: string, a: Pt, b: Pt): SplitResult {
  const room = m.rooms.find((r) => r.id === roomId)
  if (!room) return { ok: false, reason: "miss" }
  const L = dist(a, b)
  const best = chords(room.polygon, a, b)
    .map((c) => ({ c, overlap: Math.min(L, c[1].t) - Math.max(0, c[0].t) }))
    .filter((x) => x.overlap > 1)
    .sort((x, y) => y.overlap - x.overlap)[0]
  if (!best) return { ok: false, reason: "miss" }
  const [from, to] = best.c
  const parts = [ring(room.polygon, from, to), ring(room.polygon, to, from)].sort(
    (x, y) => areaOf(y) - areaOf(x),
  )
  if (
    parts.some(
      (p) =>
        p.length < 3 ||
        areaOf(p) < MIN_ZONE_MM2 ||
        roomArea({ ...room, polygon: p }, m.walls) * 1e6 < MIN_ZONE_MM2,
    )
  )
    return { ok: false, reason: "small" }
  const newId = nextId("r", m.rooms)
  const zone: Room = {
    ...room,
    id: newId,
    number: nextNumber(m.rooms),
    name: ROOM_LABELS.other,
    type: "other",
    polygon: parts[1],
    confidence: null,
  }
  const rooms = m.rooms.flatMap((r) =>
    r.id === roomId ? [{ ...r, polygon: parts[0] }, zone] : [r],
  )
  const fixed = m.fixed.map((f) =>
    f.room_id === roomId && pointInPolygon(f.position, parts[1]) ? { ...f, room_id: newId } : f,
  )
  return { ok: true, model: recompute({ ...m, rooms, fixed }), newId, cut: [from.p, to.p] }
}

const twoDigits = (n: number) => String(n).padStart(2, "0")
const nextNumber = (rooms: Room[]) =>
  twoDigits(Math.max(rooms.length, ...rooms.map((r) => Number(r.number) || 0)) + 1)

/** Точка точно внутри контура: центр масс, а у вогнутого середина самого длинного отрезка. */
export function interiorPoint(poly: Pt[]): Pt {
  const c = centroid(poly)
  if (pointInPolygon(c, poly)) return c
  const [longest] = chords(poly, c, { x: c.x + 1000, y: c.y }).sort(
    (x, y) => y[1].t - y[0].t - (x[1].t - x[0].t),
  )
  if (!longest) return poly[0]
  return { x: (longest[0].p.x + longest[1].p.x) / 2, y: c.y }
}

/** Помещения лежат внутри контура и вместе закрывают его целиком. */
function covers(polygon: Pt[], rooms: Room[]): boolean {
  const inside = rooms.every((r) =>
    r.polygon.every((p) => pointInPolygon(p, polygon) || edgeDist(p, polygon) <= EDGE_TOL),
  )
  const area = areaOf(polygon)
  const sum = rooms.reduce((s, r) => s + areaOf(r.polygon), 0)
  return inside && Math.abs(sum - area) <= Math.max(50_000, area * 0.01)
}

/**
 * Узлы стен на рёбрах контура, как attach_nodes на сервере. detect_rooms их убирает, а без них
 * ребро вдоль двух стен не считается лежащим на стене: площадь завышена и узел не тянет контур.
 */
function attachNodes(polygon: Pt[], m: Model): Pt[] {
  const nodes = m.walls.flatMap((w) => [w.start, w.end])
  return polygon.flatMap((a, i) => {
    const b = polygon[(i + 1) % polygon.length]
    const inner = nodes
      .filter((n) => dist(n, a) > 0 && dist(n, b) > 0 && distToSegment(n, a, b) < 1)
      .sort((p, q) => dist(p, a) - dist(q, a))
      .filter((n, k, all) => k === 0 || dist(n, all[k - 1]) > 0)
    return [a, ...inner.map((n) => ({ ...n }))]
  })
}

export type Detected = {
  rooms: Room[]
  /** Сколько зон без стен между ними оставили как есть. */
  keptZones: number
  /** Сколько помещений слилось, потому что контур стен изменился. */
  lostZones: number
}

/**
 * Помещения по контурам стен, которые нашёл сервер. Имя, тип и id берутся у старого помещения на
 * том же месте. Сервер видит только стены, поэтому контур, целиком закрытый несколькими старыми
 * помещениями, это ручные зоны: их не сливаем.
 */
export function mergeDetected(
  m: Model,
  contours: Pt[][],
  { keepZones = true }: { keepZones?: boolean } = {},
): Detected {
  const polygons = contours.map((p) => attachNodes(p, m))
  const used = new Set<string>()
  const slots = new Map<Pt[], Room[]>()
  let keptZones = 0
  let lostZones = 0
  // от малых контуров к большим: помещение внутри другого не достанется внешнему
  const order = [...polygons].sort((a, b) => areaOf(a) - areaOf(b))
  for (const polygon of order) {
    const olds = m.rooms.filter(
      (r) => !used.has(r.id) && pointInPolygon(interiorPoint(r.polygon), polygon),
    )
    if (keepZones && olds.length > 1 && covers(polygon, olds)) {
      keptZones += olds.length
      olds.forEach((r) => used.add(r.id))
      slots.set(polygon, olds)
      continue
    }
    if (keepZones && olds.length > 1) lostZones += olds.length
    const main = olds.sort((a, b) => areaOf(b.polygon) - areaOf(a.polygon))[0]
    olds.forEach((r) => used.add(r.id))
    if (main) slots.set(polygon, [{ ...main, polygon, confidence: null }])
  }
  const rooms: Room[] = []
  for (const polygon of polygons) {
    let found = slots.get(polygon)
    if (!found) {
      const old = m.rooms.find(
        (r) => !used.has(r.id) && pointInPolygon(interiorPoint(polygon), r.polygon),
      )
      if (old) used.add(old.id)
      found = [
        old
          ? { ...old, polygon, confidence: null }
          : {
              id: nextId("r", [...m.rooms, ...rooms]),
              number: null,
              name: ROOM_LABELS.other,
              type: "other",
              polygon,
              area_m2: null,
              wet: false,
              confidence: null,
            },
      ]
    }
    rooms.push(...found)
  }
  return { rooms: rooms.map((r, i) => ({ ...r, number: twoDigits(i + 1) })), keptZones, lostZones }
}
