/**
 * Логика анкеты. Повторяет apps/api/app/domain/brief/{logic,state}.py, тест logic.test.ts
 * сверяет обе реализации на packages/brief/fixtures/families.expected.json.
 * Сравнение с null всегда false (в json-logic-js null приводится к 0).
 */
import type { Answers, BriefConfig, Option, Person, PlanVars, Question } from "./types"

export const AUTO = "auto"
type Data = Record<string, unknown>

export function truthy(v: unknown): boolean {
  if (Array.isArray(v)) return v.length > 0
  return Boolean(v)
}

export function getVar(data: unknown, path: unknown, def: unknown = null): unknown {
  if (path === "" || path == null) return data
  let cur: unknown = data
  for (const part of String(path).split(".")) {
    if (cur && typeof cur === "object" && !Array.isArray(cur) && part in (cur as object)) {
      cur = (cur as Record<string, unknown>)[part]
    } else if (Array.isArray(cur) && /^\d+$/.test(part) && Number(part) < cur.length) {
      cur = cur[Number(part)]
    } else return def
  }
  return cur == null ? def : cur
}

const num = (v: unknown): number | null => {
  if (typeof v === "number") return v
  if (typeof v === "string" && v.trim() !== "" && !Number.isNaN(Number(v))) return Number(v)
  return null
}

function cmp(op: string, a: unknown, b: unknown): boolean {
  const x = num(a)
  const y = num(b)
  if (x == null || y == null) return false
  return op === "<" ? x < y : op === "<=" ? x <= y : op === ">" ? x > y : x >= y
}

function eq(a: unknown, b: unknown): boolean {
  if (a == null || b == null) return a == null && b == null
  if (typeof a === "number" && typeof b === "number") return a === b
  if (typeof a === "boolean" || typeof b === "boolean") return a === b
  return JSON.stringify(a) === JSON.stringify(b)
}

export function apply(rule: unknown, data: Data): unknown {
  if (Array.isArray(rule)) return rule.map((r) => apply(r, data))
  if (!rule || typeof rule !== "object") return rule
  const keys = Object.keys(rule)
  if (keys.length !== 1) return rule
  const op = keys[0]
  const raw = (rule as Record<string, unknown>)[op]
  const args = Array.isArray(raw) ? raw : [raw]

  if (op === "var") {
    const path = args.length ? apply(args[0], data) : ""
    return getVar(data, path, args.length > 1 ? apply(args[1], data) : null)
  }
  if (op === "if") {
    let i = 0
    for (; i + 1 < args.length; i += 2)
      if (truthy(apply(args[i], data))) return apply(args[i + 1], data)
    return i < args.length ? apply(args[i], data) : null
  }
  if (op === "and") {
    let v: unknown = true
    for (const a of args) {
      v = apply(a, data)
      if (!truthy(v)) return v
    }
    return v
  }
  if (op === "or") {
    let v: unknown = false
    for (const a of args) {
      v = apply(a, data)
      if (truthy(v)) return v
    }
    return v
  }
  const vals = args.map((a) => apply(a, data))
  switch (op) {
    case "!":
      return !truthy(vals[0])
    case "!!":
      return truthy(vals[0])
    case "==":
    case "===":
      return eq(vals[0], vals[1])
    case "!=":
    case "!==":
      return !eq(vals[0], vals[1])
    case "<":
    case "<=":
    case ">":
    case ">=":
      return vals.length === 3
        ? cmp(op, vals[0], vals[1]) && cmp(op, vals[1], vals[2])
        : cmp(op, vals[0], vals[1])
    case "in": {
      const [a, b] = vals
      if (Array.isArray(b)) return b.some((x) => eq(x, a))
      if (typeof b === "string" && typeof a === "string") return b.includes(a)
      return false
    }
  }
  throw new Error(`Неизвестная операция JSONLogic: ${op}`)
}

const ans = (answers: Answers, id: string) => (answers[id] === AUTO ? undefined : answers[id])

export function defaultRooms(
  answers: Answers,
  kidsCount: number,
  plan: PlanVars,
): Record<string, string> {
  const wfh = ans(answers, "q_wfh")
  const needs = (ans(answers, "q_wfh_needs") as string[] | undefined) ?? []
  const overnight = ans(answers, "q_guests_overnight")
  const hobbies = (ans(answers, "q_hobbies") as string[] | undefined) ?? []
  return {
    // в студии жилых комнат нет: спальня по умолчанию зоной
    bedroom_parents: plan.rooms_count === 0 ? "zone" : "room",
    kids: kidsCount ? "room" : "none",
    office: wfh == null || wfh === "none" ? "none" : needs.includes("quiet_door") ? "room" : "zone",
    wardrobe: "none",
    laundry: "none",
    storage: "none",
    guest: overnight === "often" ? "room" : overnight === "sometimes" ? "zone" : "none",
    sport: hobbies.includes("sport") ? "zone" : "none",
  }
}

export type Derived = {
  people_count: number
  adults_count: number
  kids_count: number
  elderly_count: number
  max_kid_age: number | null
  min_kid_age: number | null
  has_pets: boolean
  has_cat: boolean
  has_dog: boolean
  rooms: Record<string, string>
  rooms_needed: number
}

export function derived(answers: Answers, plan: PlanVars): Derived {
  const people = (ans(answers, "q_people") as Person[] | undefined) ?? []
  const kids = people.filter((p) => p.role === "child")
  const ages = kids.map((p) => p.age).filter((a): a is number => Number.isInteger(a))
  const pets = (ans(answers, "q_pets") as string[] | undefined) ?? []
  const kidsCount = kids.length
  const rooms: Record<string, string> = {
    ...defaultRooms(answers, kidsCount, plan),
    ...((ans(answers, "q_rooms") as Record<string, string> | undefined) ?? {}),
  }
  if (!kidsCount) rooms.kids = "none"
  const kidsRooms = ans(answers, "q_kids_rooms")
  let needed = 0
  for (const [row, mode] of Object.entries(rooms)) {
    if (mode !== "room") continue
    needed += row === "kids" ? (kidsRooms === "separate" ? kidsCount : 1) : 1
  }
  const kitchen = ans(answers, "q_kitchen_type")
  const combined =
    kitchen === "kitchen_living" || (kitchen !== "separate" && Boolean(plan.has_kitchen_living))
  if (!combined) needed += 1
  return {
    people_count: people.length,
    adults_count: people.filter((p) => p.role === "adult").length,
    kids_count: kidsCount,
    elderly_count: people.filter((p) => p.role === "elderly").length,
    max_kid_age: ages.length ? Math.max(...ages) : null,
    min_kid_age: ages.length ? Math.min(...ages) : null,
    has_pets: pets.some((p) => p !== "none"),
    has_cat: pets.includes("cat"),
    has_dog: pets.includes("small_dog") || pets.includes("big_dog"),
    rooms,
    rooms_needed: needed,
  }
}

export const context = (answers: Answers, plan: PlanVars) => ({
  answers,
  plan,
  derived: derived(answers, plan),
})
const shown = (rule: unknown, ctx: Data) => rule == null || truthy(apply(rule, ctx))

/** Видимые вопросы и действующие ответы, по порядку анкеты (как resolve на бэке). */
export function resolve(cfg: BriefConfig, answers: Answers, plan: PlanVars) {
  const effective: Answers = {}
  const visible: string[] = []
  for (const b of cfg.blocks) {
    if (!shown(b.show_if, context(effective, plan))) continue
    for (const q of b.questions) {
      if (shown(q.show_if, context(effective, plan))) {
        visible.push(q.id)
        if (q.id in answers) effective[q.id] = answers[q.id]
      }
    }
  }
  return { visible, effective }
}

export function visibleOptions(q: Question, ctx: Data): Option[] {
  return (q.options ?? []).filter((o) => shown(o.show_if, ctx))
}

export function visibleRows(q: Question, ctx: Data) {
  return (q.rows ?? []).filter((r) => shown(r.show_if, ctx))
}

/** Возраст ребёнка обязателен: по нему подбираются мебель и рабочее место. */
export const childWithoutAge = (v: unknown) =>
  Array.isArray(v) && (v as Person[]).some((p) => p.role === "child" && !Number.isInteger(p.age))

export function isAnswered(q: Question, v: unknown): boolean {
  if (v == null) return false
  if (q.required) {
    if (v === AUTO) return false
    if (q.type === "people")
      return (v as Person[]).some((p) => p.role === "adult") && !childWithoutAge(v)
    if (Array.isArray(v)) return v.length > 0
  }
  return true
}

/** 3 пары «эта или эта»: где больше понравившихся стилей, при равенстве по порядку в конфиге. */
export function pickPairs(cfg: BriefConfig, likes: string[], count = 3): [string, string][] {
  return cfg.style_pairs
    .map((p, i) => ({ p, i, score: p.filter((s) => likes.includes(s)).length }))
    .sort((a, b) => b.score - a.score || a.i - b.i)
    .slice(0, count)
    .map((x) => x.p)
}
