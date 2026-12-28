/** Исправления в одно нажатие для замечаний к плану (validate.py и распознавание). */
import {
  along,
  dist,
  distToSegment,
  moveNode,
  projectOnWall,
  recompute,
  wallDir,
  wallLength,
} from "."
import type { Issue, Model, Opening, OpeningType, Pt, Wall } from "./types"

export type Fix = { label: string; apply: (m: Model) => Model }

/** Ниже этой уверенности распознавание просит проверить проём (confidence.py, OPENING_OK). */
const OPENING_OK = 0.6
const JOINED = 5 // SNAP_MM на сервере: ближе этого конец стены считается соединённым
const REACH = 1500 // дальше стену не тянем: скорее всего, она лишняя
const NEAR = 300 // концы ближе этого должны были сойтись: половина самой толстой стены с запасом
const MARGIN = 50
const WIDTH: Record<OpeningType, [number, number]> = {
  door: [600, 1200],
  window: [400, 3000],
  balcony_door: [300, 4000],
  arch: [300, 4000],
}

export const unsure = (m: Model) =>
  m.openings.filter((o) => o.confidence != null && o.confidence < OPENING_OK)

/** Смена типа проёма вместе с высотами. Человек посмотрел, сомнение распознавания снимаем. */
export function convertOpening(o: Opening, type: OpeningType): Opening {
  if (o.type === type) return { ...o, confidence: null }
  const window = type === "window"
  const swing = type === "door" || type === "balcony_door"
  return {
    ...o,
    type,
    confidence: null,
    sill_height: window ? 850 : 0,
    height: window ? 1500 : o.type === "window" ? 2100 : o.height,
    swing: !swing ? "none" : o.swing === "none" ? "left_in" : o.swing,
  }
}

const patchOpening = (m: Model, id: string, f: (o: Opening) => Opening): Model => ({
  ...m,
  openings: m.openings.map((o) => (o.id === id ? f(o) : o)),
})

const dropWall = (m: Model, id: string): Model =>
  recompute({
    ...m,
    walls: m.walls.filter((w) => w.id !== id),
    openings: m.openings.filter((o) => o.wall_id !== id),
  })

const loose = (m: Model, w: Wall, p: Pt) =>
  !m.walls.some((x) => x.id !== w.id && distToSegment(p, x.start, x.end) <= JOINED)

const skewed = (w: Wall) => {
  const [dx, dy] = [Math.abs(w.end.x - w.start.x), Math.abs(w.end.y - w.start.y)]
  return Math.min(dx, dy) > 0 && Math.min(dx, dy) / Math.max(dx, dy) < 0.035
}

/** Сколько изъянов оставит правка: из двух способов берём тот, что портит меньше. */
const flaws = (m: Model) =>
  m.walls.reduce(
    (n, w) => n + Number(skewed(w)) + Number(loose(m, w, w.start)) + Number(loose(m, w, w.end)),
    0,
  )
const best = (variants: Model[]) => variants.reduce((a, b) => (flaws(b) < flaws(a) ? b : a))

/** Куда дотянуть висячий конец: пересечение оси стены с соседней, вперёд или назад. */
function reach(m: Model, w: Wall, end: "start" | "end"): Pt | null {
  const p = w[end]
  const d = wallDir(w)
  const s = end === "end" ? 1 : -1
  let hit: { t: number; p: Pt } | null = null
  for (const x of m.walls) {
    if (x.id === w.id) continue
    const e = wallDir(x)
    const den = d.x * e.y - d.y * e.x
    if (Math.abs(den) < 0.1) continue
    const t = ((x.start.x - p.x) * e.y - (x.start.y - p.y) * e.x) / den
    const q = { x: Math.round(p.x + d.x * t), y: Math.round(p.y + d.y * t) }
    if (Math.abs(t) > REACH || wallLength(w) + t * s < 100) continue
    if (dist(q, along(x, projectOnWall(x, q))) > JOINED) continue
    if (!hit || Math.abs(t) < Math.abs(hit.t)) hit = { t, p: q }
  }
  return hit?.p ?? null
}

const looseEnds = (m: Model) =>
  m.walls.reduce((n, w) => n + Number(loose(m, w, w.start)) + Number(loose(m, w, w.end)), 0)

/** Соединить висячие концы стены: дотянуть до оси соседней или свести с близким узлом. */
function connect(m: Model, id: string): Model | null {
  let next = m
  for (const end of ["start", "end"] as const) {
    const w = next.walls.find((x) => x.id === id)!
    const p = w[end]
    if (!loose(next, w, p)) continue
    const to = reach(next, w, end)
    // оси соседних стен разошлись на толщину: концы рядом, но не в одной точке
    const near = next.walls
      .filter((x) => x.id !== id)
      .flatMap((x) => [x.start, x.end])
      .filter((q) => dist(p, q) <= NEAR)
    const joined = [
      ...(to ? [moveNode(next, p, to)] : []),
      ...near.flatMap((q) => [moveNode(next, p, q), moveNode(next, q, p)]),
    ].filter((x) => looseEnds(x) < looseEnds(next) && x.walls.every((v) => wallLength(v) >= 100))
    if (!joined.length) return null
    next = best(joined)
  }
  return next === m ? null : next
}

/** Короткая стена стягивается в точку: соседние стены остаются соединены. */
function collapse(m: Model, w: Wall): Model {
  const pull = (from: Pt, to: Pt) => {
    const next = dropWall(moveNode(m, from, to), w.id)
    const rooms = next.rooms.map((r) => ({
      ...r,
      polygon: r.polygon.filter((p, i, all) => dist(p, all[(i + 1) % all.length]) > 0),
    }))
    return recompute({ ...next, rooms })
  }
  return best([pull(w.end, w.start), pull(w.start, w.end)])
}

function straighten(m: Model, w: Wall): Model {
  const flatX = Math.abs(w.end.x - w.start.x) > Math.abs(w.end.y - w.start.y)
  const level = (p: Pt, to: Pt) => (flatX ? { x: p.x, y: to.y } : { x: to.x, y: p.y })
  return best([
    moveNode(m, w.end, level(w.end, w.start)),
    moveNode(m, w.start, level(w.start, w.end)),
  ])
}

const resize = (m: Model, o: Opening, width: number) =>
  patchOpening(m, o.id, (x) => ({
    ...x,
    width,
    offset: Math.max(0, Math.round(x.offset + (x.width - width) / 2)),
  }))

function wallFixes(m: Model, w: Wall, code: string): Fix[] {
  const drop: Fix = { label: "Убрать стену", apply: (x) => dropWall(x, w.id) }
  if (code === "wall_short") return [{ label: "Убрать стену", apply: (x) => collapse(x, w) }]
  if (code === "wall_dangling") {
    if (!connect(m, w.id)) return [drop]
    return [{ label: "Дотянуть до стены", apply: (x) => connect(x, w.id) ?? x }, drop]
  }
  if (code === "wall_skew") return [{ label: "Выровнять", apply: (x) => straighten(x, w) }]
  return []
}

function openingFixes(m: Model, o: Opening, code: string): Fix[] {
  const drop: Fix = {
    label: "Убрать проём",
    apply: (x) => ({ ...x, openings: x.openings.filter((y) => y.id !== o.id) }),
  }
  const arch: Fix = {
    label: "Проём без двери",
    apply: (x) => patchOpening(x, o.id, (y) => convertOpening(y, "arch")),
  }
  const w = m.walls.find((x) => x.id === o.wall_id)
  const [min, max] = WIDTH[o.type]
  if (code === "opening_outside" && w) {
    const width = Math.min(o.width, wallLength(w) - 2 * MARGIN)
    if (width < min) return [drop]
    const offset = Math.max(MARGIN, Math.min(o.offset, wallLength(w) - MARGIN - width))
    return [
      {
        label: width < o.width ? "Вписать в стену" : "Отодвинуть от угла",
        apply: (x) => patchOpening(x, o.id, (y) => ({ ...y, offset, width })),
      },
      drop,
    ]
  }
  if (code === "door_width" || code === "window_width") {
    const width = Math.max(min, Math.min(max, o.width))
    const fit: Fix = { label: `Ширина ${width} мм`, apply: (x) => resize(x, o, width) }
    return code === "door_width" ? [arch, fit] : [fit, drop]
  }
  if (code === "window_interior") return [arch, drop]
  if (code === "opening_overlap" || code === "opening_no_wall") return [drop]
  return []
}

export function fixesFor(m: Model, issue: Pick<Issue, "code" | "element_id">): Fix[] {
  const w = m.walls.find((x) => x.id === issue.element_id)
  if (w) return wallFixes(m, w, issue.code)
  const o = m.openings.find((x) => x.id === issue.element_id)
  return o ? openingFixes(m, o, issue.code) : []
}
