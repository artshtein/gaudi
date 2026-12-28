/**
 * Геометрия редактора. Повторяет apps/api/app/domain/apartment/geometry.py:
 * площади по внутренним граням стен, сдвиг узлов, привязки. Все величины в мм.
 */
import type { Schemas } from "@/lib/http"

import {
  OUTDOOR_ROOMS,
  WET_ROOMS,
  type Fixed,
  type Model,
  type Opening,
  type Pt,
  type Room,
  type Wall,
} from "./types"

export * from "./types"

export const GRID = 10
export const NODE_SNAP = 5

export function normalize(m: Schemas["ApartmentModel"]): Model {
  const meta = m.meta ?? {}
  return {
    schema_version: m.schema_version ?? "1.0",
    units: "mm",
    meta: {
      source: meta.source ?? "manual",
      template_id: meta.template_id ?? null,
      ceiling_height: meta.ceiling_height ?? 2700,
      ceiling_height_ref: meta.ceiling_height_ref ?? "rough_floor",
      declared_area_m2: meta.declared_area_m2 ?? null,
      floor: meta.floor ?? null,
      north_angle_deg: meta.north_angle_deg ?? null,
      underlay: meta.underlay
        ? {
            key: meta.underlay.key,
            width_mm: meta.underlay.width_mm ?? 12000,
            offset: meta.underlay.offset ?? { x: 0, y: 0 },
            opacity: meta.underlay.opacity ?? 0.5,
          }
        : null,
    },
    walls: (m.walls ?? []).map((w) => ({
      id: w.id,
      start: w.start,
      end: w.end,
      thickness: w.thickness,
      height: w.height ?? null,
      kind: w.kind ?? "interior",
      load_bearing: w.load_bearing ?? "unknown",
      material: w.material ?? "unknown",
      confidence: w.confidence ?? null,
    })),
    openings: (m.openings ?? []).map((o) => ({
      id: o.id,
      type: o.type,
      wall_id: o.wall_id,
      offset: o.offset,
      width: o.width,
      height: o.height,
      sill_height: o.sill_height ?? 0,
      swing: o.swing ?? "none",
      radiator_below: o.radiator_below ?? false,
      confidence: o.confidence ?? null,
    })),
    rooms: (m.rooms ?? []).map((r) => ({
      ...r,
      number: r.number ?? null,
      area_m2: r.area_m2 ?? null,
      wet: r.wet ?? false,
    })),
    fixed: (m.fixed ?? []).map((f) => ({
      id: f.id,
      type: f.type,
      position: f.position,
      size: f.size,
      rotation: f.rotation ?? 0,
      wall_id: f.wall_id ?? null,
      room_id: f.room_id ?? null,
    })),
    dimensions: m.dimensions ?? [],
  }
}

export const dist = (a: Pt, b: Pt) => Math.hypot(b.x - a.x, b.y - a.y)
export const same = (a: Pt, b: Pt, tol = NODE_SNAP) => dist(a, b) <= tol
export const wallLength = (w: Pick<Wall, "start" | "end">) => Math.round(dist(w.start, w.end))

export function wallDir(w: Pick<Wall, "start" | "end">): Pt {
  const L = dist(w.start, w.end) || 1
  return { x: (w.end.x - w.start.x) / L, y: (w.end.y - w.start.y) / L }
}

/** Нормаль слева от направления стены (в координатах с Y вниз). */
export function wallNormal(w: Pick<Wall, "start" | "end">): Pt {
  const d = wallDir(w)
  return { x: -d.y, y: d.x }
}

export const along = (w: Pick<Wall, "start" | "end">, t: number): Pt => {
  const d = wallDir(w)
  return { x: w.start.x + d.x * t, y: w.start.y + d.y * t }
}

export function polygonArea(pts: Pt[]): number {
  let s = 0
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i]
    const b = pts[(i + 1) % pts.length]
    s += a.x * b.y - b.x * a.y
  }
  return s / 2
}

export function centroid(pts: Pt[]): Pt {
  let a = 0
  let cx = 0
  let cy = 0
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i]
    const q = pts[(i + 1) % pts.length]
    const f = p.x * q.y - q.x * p.y
    a += f
    cx += (p.x + q.x) * f
    cy += (p.y + q.y) * f
  }
  if (Math.abs(a) < 1e-9) {
    return {
      x: pts.reduce((s, p) => s + p.x, 0) / pts.length,
      y: pts.reduce((s, p) => s + p.y, 0) / pts.length,
    }
  }
  return { x: cx / (3 * a), y: cy / (3 * a) }
}

function lineIntersection(p1: Pt, p2: Pt, p3: Pt, p4: Pt): Pt {
  const den = (p1.x - p2.x) * (p3.y - p4.y) - (p1.y - p2.y) * (p3.x - p4.x)
  if (Math.abs(den) < 1e-9) return p2
  const t = ((p1.x - p3.x) * (p3.y - p4.y) - (p1.y - p3.y) * (p3.x - p4.x)) / den
  return { x: p1.x + t * (p2.x - p1.x), y: p1.y + t * (p2.y - p1.y) }
}

export function insetPolygon(pts: Pt[], insets: number[]): Pt[] {
  const n = pts.length
  const sign = polygonArea(pts) > 0 ? 1 : -1
  const lines: [Pt, Pt][] = []
  for (let i = 0; i < n; i++) {
    const a = pts[i]
    const b = pts[(i + 1) % n]
    const L = dist(a, b) || 1
    const nx = (-(b.y - a.y) / L) * sign
    const ny = ((b.x - a.x) / L) * sign
    const d = insets[i]
    lines.push([
      { x: a.x + nx * d, y: a.y + ny * d },
      { x: b.x + nx * d, y: b.y + ny * d },
    ])
  }
  return lines.map((b, i) => {
    const a = lines[(i - 1 + n) % n]
    return lineIntersection(a[0], a[1], b[0], b[1])
  })
}

export function distToSegment(p: Pt, a: Pt, b: Pt): number {
  const L2 = (b.x - a.x) ** 2 + (b.y - a.y) ** 2
  if (L2 === 0) return dist(p, a)
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * (b.x - a.x) + (p.y - a.y) * (b.y - a.y)) / L2))
  return dist(p, { x: a.x + t * (b.x - a.x), y: a.y + t * (b.y - a.y) })
}

/** Проекция точки на ось стены: расстояние от начала стены (мм, в пределах стены). */
export function projectOnWall(w: Wall, p: Pt): number {
  const d = wallDir(w)
  const t = (p.x - w.start.x) * d.x + (p.y - w.start.y) * d.y
  return Math.max(0, Math.min(wallLength(w), t))
}

export function roomInsets(room: Room, walls: Wall[]): number[] {
  const n = room.polygon.length
  const out: number[] = []
  for (let i = 0; i < n; i++) {
    const p = room.polygon[i]
    const q = room.polygon[(i + 1) % n]
    let t = 0
    for (const w of walls) {
      if (distToSegment(p, w.start, w.end) <= 20 && distToSegment(q, w.start, w.end) <= 20) {
        t = Math.max(t, w.thickness)
      }
    }
    out.push(t / 2)
  }
  return out
}

export function roomArea(room: Room, walls: Wall[]): number {
  const inner = insetPolygon(room.polygon, roomInsets(room, walls))
  // как round_area на бэкенде: сотые м², половина вверх
  return Math.floor(Math.abs(polygonArea(inner)) / 10_000 + 0.5) / 100
}

export function recompute(m: Model): Model {
  return {
    ...m,
    rooms: m.rooms.map((r) => ({
      ...r,
      area_m2: roomArea(r, m.walls),
      wet: WET_ROOMS.has(r.type),
    })),
  }
}

export function totalArea(m: Model): number {
  const s = m.rooms
    .filter((r) => !OUTDOOR_ROOMS.has(r.type))
    .reduce((a, r) => a + (r.area_m2 ?? 0), 0)
  return Math.round(s * 100) / 100
}

/**
 * Двигает узел: все концы стен и вершины помещений в этой точке. Граница зон упирается в стену
 * не в узле: такая вершина едет вместе со стеной, на том же расстоянии от её неподвижного конца.
 */
export function moveNode(m: Model, from: Pt, to: Pt): Model {
  const mv = (p: Pt) => (same(p, from) ? { x: to.x, y: to.y } : p)
  const nodes = m.walls.flatMap((w) => [w.start, w.end])
  const moved = m.walls
    .filter((w) => same(w.start, from) !== same(w.end, from))
    .map((w) => ({ w, fixed: same(w.start, from) ? w.end : w.start }))
  const mvVertex = (p: Pt) => {
    if (same(p, from)) return { x: to.x, y: to.y }
    const host = moved.find(({ w }) => distToSegment(p, w.start, w.end) <= 1)
    if (!host || nodes.some((n) => same(n, p))) return p
    const axis = { start: host.fixed, end: to }
    const q = along(axis, Math.min(dist(host.fixed, p), dist(host.fixed, to)))
    return { x: Math.round(q.x), y: Math.round(q.y) }
  }
  return recompute({
    ...m,
    walls: m.walls.map((w) => ({ ...w, start: mv(w.start), end: mv(w.end) })),
    rooms: m.rooms.map((r) => ({ ...r, polygon: r.polygon.map(mvVertex) })),
  })
}

export function setWallLength(m: Model, wallId: string, length: number): Model {
  const w = m.walls.find((x) => x.id === wallId)
  if (!w || length <= 0) return m
  const d = wallDir(w)
  const end = { x: Math.round(w.start.x + d.x * length), y: Math.round(w.start.y + d.y * length) }
  return moveNode(m, w.end, end)
}

/** Отступ проёма от угла, меньше которого сервер считает модель ошибочной. */
const OPENING_MARGIN = 50
export const WALL_THICKNESS = { min: 50, max: 800 }

/** Проём после масштаба: края округляются вместе со стеной и не выходят за неё. */
function scaleOpening(o: Opening, k: number, before: number, after: number): Opening {
  const right = before - o.offset - o.width
  const start = Math.round(o.offset * k)
  let width = Math.max(1, Math.round((o.offset + o.width) * k) - start)
  if (right >= 0) width = Math.min(width, after)
  // проём стоял не вплотную к углу, значит и после пересчёта не должен
  const min = Math.min(o.offset, OPENING_MARGIN)
  const max = after - width - Math.min(right, OPENING_MARGIN)
  const offset = max >= min ? Math.max(min, Math.min(max, start)) : Math.min(start, after - width)
  return { ...o, offset: Math.max(0, offset), width }
}

/**
 * Масштаб всей модели относительно точки `origin`. Меняется всё, что снято с картинки: стены,
 * проёмы, контуры, подложка и толщина распознанных стен (у них есть confidence). Не меняются
 * высоты (их на плане нет), толщина нарисованных стен и размеры стояков: это типовые величины.
 */
export function scaleModel(m: Model, k: number, origin: Pt = { x: 0, y: 0 }): Model {
  const s = (p: Pt) => ({
    x: Math.round(origin.x + (p.x - origin.x) * k),
    y: Math.round(origin.y + (p.y - origin.y) * k),
  })
  const walls = m.walls.map((w) => ({
    ...w,
    start: s(w.start),
    end: s(w.end),
    thickness:
      w.confidence == null
        ? w.thickness
        : Math.max(WALL_THICKNESS.min, Math.min(WALL_THICKNESS.max, Math.round(w.thickness * k))),
  }))
  const lengths = new Map(m.walls.map((w, i) => [w.id, [wallLength(w), wallLength(walls[i])]]))
  return recompute({
    ...m,
    walls,
    openings: m.openings.map((o) => {
      const [before, after] = lengths.get(o.wall_id) ?? [Infinity, Infinity]
      return scaleOpening(o, k, before, after)
    }),
    rooms: m.rooms.map((r) => ({ ...r, polygon: r.polygon.map(s) })),
    fixed: m.fixed.map((f) => ({ ...f, position: s(f.position) })),
    dimensions: m.dimensions.map((d) => ({
      ...d,
      from: s(d.from),
      to: s(d.to),
      value: d.source === "computed" ? Math.round(d.value * k) : d.value,
    })),
    meta: m.meta.underlay
      ? {
          ...m.meta,
          underlay: {
            ...m.meta.underlay,
            width_mm: Math.round(m.meta.underlay.width_mm * k),
            offset: s(m.meta.underlay.offset),
          },
        }
      : m.meta,
  })
}

/** Масштаб по известной длине стены. Начало стены остаётся на месте, длина выходит точной. */
export function scaleByWall(m: Model, wallId: string, length: number): Model {
  const w = m.walls.find((x) => x.id === wallId)
  if (!w || length <= 0) return m
  return scaleModel(m, length / dist(w.start, w.end), w.start)
}

export const MIN_WALL = 100
export const MAX_SPAN = 50_000

/** Точка по длине и углу: 0° вправо, 90° вверх (на чертеже ось Y вниз). */
export function polarPoint(from: Pt, length: number, angleDeg: number): Pt {
  const a = (angleDeg * Math.PI) / 180
  return {
    x: Math.round(from.x + Math.cos(a) * length),
    y: Math.round(from.y - Math.sin(a) * length),
  }
}

/** Угол от точки к курсору в целых градусах, 0-359, в той же системе. */
export function cursorAngle(from: Pt, to: Pt): number {
  const a = Math.round((Math.atan2(from.y - to.y, to.x - from.x) * 180) / Math.PI)
  return (a + 360) % 360
}

/** Новая стена от точки до точки: общая для клика и ввода с клавиатуры. null: слишком короткая. */
export function addWall(m: Model, start: Pt, to: Pt, kind: Wall["kind"]): Model | null {
  // почти попали в узел: встаём точно в него, иначе контур не замкнётся
  const node = m.walls.flatMap((w) => [w.start, w.end]).find((n) => same(n, to))
  const end = node ? { ...node } : to
  if (dist(start, end) < MIN_WALL) return null
  const wall: Wall = {
    id: nextId("w", m.walls),
    start,
    end,
    thickness: kind === "exterior" ? 300 : kind === "interior" ? 200 : 100,
    height: null,
    kind,
    load_bearing: kind === "partition" ? "no" : "unknown",
    material: "unknown",
    confidence: null,
  }
  return recompute({ ...m, walls: [...m.walls, wall] })
}

export const snapGrid = (v: number, g = GRID) => Math.round(v / g) * g

/** Привязка точки: к узлу стены, иначе к сетке; к ортогонали от опорной точки. */
export function snapPoint(m: Model, p: Pt, nodeRadius: number, from?: Pt): Pt {
  for (const w of m.walls) {
    for (const n of [w.start, w.end]) if (dist(n, p) <= nodeRadius) return { ...n }
  }
  let q = { x: snapGrid(p.x), y: snapGrid(p.y) }
  if (from) {
    const dx = Math.abs(q.x - from.x)
    const dy = Math.abs(q.y - from.y)
    if (dy < dx * 0.09) q = { x: q.x, y: from.y }
    else if (dx < dy * 0.09) q = { x: from.x, y: q.y }
  }
  return q
}

export function pointInPolygon(p: Pt, poly: Pt[]): boolean {
  let inside = false
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i]
    const b = poly[j]
    if (a.y > p.y !== b.y > p.y && p.x < ((b.x - a.x) * (p.y - a.y)) / (b.y - a.y) + a.x)
      inside = !inside
  }
  return inside
}

export function bounds(m: Model): { x: number; y: number; w: number; h: number } {
  const pts: Pt[] = [
    ...m.walls.flatMap((w) => [w.start, w.end]),
    ...m.rooms.flatMap((r) => r.polygon),
  ]
  if (m.meta.underlay && pts.length === 0) {
    const u = m.meta.underlay
    return { x: u.offset.x, y: u.offset.y, w: u.width_mm, h: u.width_mm * 0.75 }
  }
  if (pts.length === 0) return { x: -1000, y: -1000, w: 12000, h: 9000 }
  const xs = pts.map((p) => p.x)
  const ys = pts.map((p) => p.y)
  const x0 = Math.min(...xs)
  const y0 = Math.min(...ys)
  return { x: x0, y: y0, w: Math.max(...xs) - x0, h: Math.max(...ys) - y0 }
}

/** Отрезки цепочки размеров вдоль стены: простенки и проёмы, мм от начала стены. */
export function wallChain(w: Wall, openings: Opening[]): number[] {
  const L = wallLength(w)
  const cuts = new Set<number>([0, L])
  for (const o of openings) {
    if (o.wall_id !== w.id) continue
    cuts.add(Math.max(0, Math.min(L, o.offset)))
    cuts.add(Math.max(0, Math.min(L, o.offset + o.width)))
  }
  return [...cuts].sort((a, b) => a - b)
}

export function nextId(prefix: string, items: { id: string }[]): string {
  let n = items.length + 1
  const ids = new Set(items.map((i) => i.id))
  while (ids.has(`${prefix}${n}`)) n++
  return `${prefix}${n}`
}

export function fixedDefaults(type: Fixed["type"]): { w: number; d: number } {
  const map: Partial<Record<Fixed["type"], { w: number; d: number }>> = {
    riser_sewer: { w: 200, d: 200 },
    riser_water: { w: 150, d: 150 },
    vent_shaft: { w: 400, d: 300 },
    vent_hole: { w: 150, d: 150 },
    column: { w: 400, d: 400 },
    electric_panel: { w: 400, d: 150 },
    lowvoltage_panel: { w: 300, d: 120 },
    radiator: { w: 800, d: 100 },
    convector: { w: 1200, d: 250 },
    water_meter: { w: 300, d: 150 },
  }
  return map[type] ?? { w: 200, d: 200 }
}
