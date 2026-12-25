import type { Model } from "../geometry"

const PARTS = [
  ["walls", "wall"],
  ["openings", "opening"],
  ["fixed", "fixed"],
  ["rooms", "room"],
] as const

const json = (v: unknown) => JSON.stringify(v)

/**
 * Что клиент сделал с планом, для события plan_edit_action. Площади помещений пересчитываются
 * вслед за стенами, поэтому первой смотрим на стены. null: план не изменился (сдвиг подложки).
 */
export function editType(before: Model, after: Model): string | null {
  const old = new Map(before.walls.map((w) => [w.id, json([w.start, w.end])]))
  if (
    before.walls.length > 1 &&
    before.walls.length === after.walls.length &&
    after.walls.every((w) => old.has(w.id) && old.get(w.id) !== json([w.start, w.end]))
  )
    return "scale"
  for (const [key, name] of PARTS) {
    const [a, b] = [before[key], after[key]]
    if (b.length > a.length) return `${name}_added`
    if (b.length < a.length) return `${name}_removed`
    if (json(a) !== json(b)) return `${name}_changed`
  }
  const size = (m: Model) => json([m.meta.ceiling_height, m.meta.declared_area_m2])
  return size(before) === size(after) ? null : "apartment_changed"
}

type History = { model: Model | null; past: Model[]; future: Model[] }

/** Новая правка в истории редактора. Загрузка, отмена и повтор правкой не считаются. */
export function newEdit(s: History, prev: History): string | null {
  const before = s.past[s.past.length - 1]
  if (s.past === prev.past || !before || !s.model || s.future.length) return null
  if (prev.future.length && s.model === prev.future[0]) return null
  return editType(before, s.model)
}
