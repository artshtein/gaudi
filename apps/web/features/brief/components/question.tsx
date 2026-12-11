"use client"

import { Minus, Plus } from "lucide-react"
import { useId } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { NativeSelect } from "@/components/ui/native-select"
import { cn } from "@/lib/utils"

import { AUTO, pickPairs, visibleOptions, visibleRows, type Derived } from "../logic"
import type { BriefConfig, Option, Person, Question } from "../types"
import { Choice } from "./choice"

type Props = {
  q: Question
  value: unknown
  onChange: (v: unknown) => void
  ctx: { answers: Record<string, unknown>; plan: Record<string, unknown>; derived: Derived }
  cfg: BriefConfig
  error?: string
}

const grid = (images?: boolean) =>
  cn("grid gap-2", images ? "grid-cols-2 sm:grid-cols-3 lg:grid-cols-4" : "sm:grid-cols-2")

function Single({ q, value, onChange, ctx }: Props) {
  const opts = visibleOptions(q, ctx)
  return (
    <div role="radiogroup" aria-labelledby={`${q.id}-t`} className={grid(q.images)}>
      {opts.map((o) => (
        <Choice
          key={o.id}
          label={o.label}
          image={q.images}
          src={o.image}
          selected={value === o.id}
          onClick={() => onChange(o.id)}
        />
      ))}
    </div>
  )
}

function Multi({ q, value, onChange, ctx }: Props) {
  const opts = visibleOptions(q, ctx)
  const cur = Array.isArray(value) ? (value as string[]) : []
  const full = q.limit != null && cur.length >= q.limit
  const toggle = (o: Option) => {
    if (cur.includes(o.id)) return onChange(cur.filter((x) => x !== o.id))
    if (o.exclusive) return onChange([o.id])
    const exclusive = new Set(opts.filter((x) => x.exclusive).map((x) => x.id))
    onChange([...cur.filter((x) => !exclusive.has(x)), o.id])
  }
  return (
    <div role="group" aria-labelledby={`${q.id}-t`} className={grid(q.images)}>
      {opts.map((o) => (
        <Choice
          key={o.id}
          role="checkbox"
          label={o.label}
          image={q.images}
          src={o.image}
          swatch={o.hex}
          selected={cur.includes(o.id)}
          disabled={full}
          onClick={() => toggle(o)}
        />
      ))}
    </div>
  )
}

function Rank({ q, value, onChange }: Props) {
  const cur = Array.isArray(value) ? (value as string[]) : []
  const limit = q.limit ?? 3
  return (
    <div role="group" aria-labelledby={`${q.id}-t`} className={grid()}>
      {(q.options ?? []).map((o) => {
        const i = cur.indexOf(o.id)
        return (
          <Choice
            key={o.id}
            role="checkbox"
            label={o.label}
            selected={i >= 0}
            badge={i >= 0 ? String(i + 1) : undefined}
            disabled={cur.length >= limit}
            onClick={() => onChange(i >= 0 ? cur.filter((x) => x !== o.id) : [...cur, o.id])}
          />
        )
      })}
    </div>
  )
}

function Palette({ q, value, onChange }: Props) {
  const cur = Array.isArray(value) ? (value as string[]) : []
  const full = cur.length >= (q.limit ?? 5)
  return (
    <div
      role="group"
      aria-labelledby={`${q.id}-t`}
      className="grid grid-cols-4 gap-2 sm:grid-cols-6 lg:grid-cols-8"
    >
      {(q.options ?? []).map((o) => {
        const on = cur.includes(o.id)
        return (
          <button
            key={o.id}
            type="button"
            role="checkbox"
            aria-checked={on}
            aria-label={o.label}
            disabled={full && !on}
            onClick={() => onChange(on ? cur.filter((x) => x !== o.id) : [...cur, o.id])}
            className={cn(
              "flex flex-col items-center gap-1 rounded-lg p-1 text-xs outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              on && "ring-2 ring-primary",
              full && !on && "opacity-40",
            )}
          >
            <span
              className="aspect-square w-full rounded-md border"
              style={{ background: o.hex }}
            />
            <span className="truncate">{o.label}</span>
          </button>
        )
      })}
    </div>
  )
}

function Scale({ q, value, onChange }: Props) {
  return (
    <div className="space-y-1">
      <div role="radiogroup" aria-labelledby={`${q.id}-t`} className="flex gap-2">
        {[1, 2, 3, 4, 5].map((n) => (
          <Button
            key={n}
            type="button"
            role="radio"
            aria-checked={value === n}
            aria-label={`${n} из 5`}
            variant={value === n ? "default" : "outline"}
            className="size-11"
            onClick={() => onChange(n)}
          >
            {n}
          </Button>
        ))}
      </div>
      <div className="flex max-w-[15.5rem] justify-between text-xs text-muted-foreground">
        <span>{q.min_label}</span>
        <span>{q.max_label}</span>
      </div>
    </div>
  )
}

const ROLE_LABEL = { adult: "Взрослый", child: "Ребёнок", elderly: "Пожилой человек" } as const
const ADD_LABEL = { adult: "Взрослого", child: "Ребёнка", elderly: "Пожилого человека" } as const

function People({ value, onChange }: Props) {
  const list = Array.isArray(value) ? (value as Person[]) : []
  const id = useId()
  const upd = (i: number, patch: Partial<Person>) =>
    onChange(list.map((p, k) => (k === i ? { ...p, ...patch } : p)))
  return (
    <div className="space-y-3">
      <ul className="space-y-2">
        {list.map((p, i) => (
          <li key={i} className="flex flex-wrap items-end gap-2 rounded-lg border p-2">
            <span className="min-w-28 self-center font-medium">{ROLE_LABEL[p.role]}</span>
            <label className="space-y-1 text-xs text-muted-foreground" htmlFor={`${id}-age-${i}`}>
              Возраст
              <Input
                id={`${id}-age-${i}`}
                className="w-20"
                inputMode="numeric"
                value={p.age ?? ""}
                onChange={(e) => {
                  const n = parseInt(e.target.value, 10)
                  upd(i, { age: Number.isNaN(n) ? null : Math.min(120, Math.max(0, n)) })
                }}
              />
            </label>
            {p.role === "child" && (
              <label className="space-y-1 text-xs text-muted-foreground" htmlFor={`${id}-g-${i}`}>
                Пол
                <NativeSelect
                  id={`${id}-g-${i}`}
                  className="w-32"
                  value={p.gender ?? ""}
                  onChange={(e) => upd(i, { gender: (e.target.value || null) as Person["gender"] })}
                >
                  <option value="">Не важно</option>
                  <option value="f">Девочка</option>
                  <option value="m">Мальчик</option>
                </NativeSelect>
              </label>
            )}
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="ml-auto"
              aria-label={`Убрать: ${ROLE_LABEL[p.role]}`}
              onClick={() => onChange(list.filter((_, k) => k !== i))}
            >
              <Minus aria-hidden /> Убрать
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        {(Object.keys(ROLE_LABEL) as Person["role"][]).map((role) => (
          <Button
            key={role}
            type="button"
            variant="outline"
            size="sm"
            disabled={list.length >= 12}
            onClick={() => onChange([...list, role === "child" ? { role, age: null } : { role }])}
          >
            <Plus aria-hidden /> {ADD_LABEL[role]}
          </Button>
        ))}
      </div>
    </div>
  )
}

function Rooms({ q, value, onChange, ctx }: Props) {
  const rows = visibleRows(q, ctx)
  const cur = { ...ctx.derived.rooms, ...((value as Record<string, string> | undefined) ?? {}) }
  return (
    <div className="space-y-2">
      {rows.map((r) => (
        <div key={r.id} className="grid items-center gap-2 sm:grid-cols-[12rem_1fr]">
          <span id={`${q.id}-${r.id}`} className="text-sm font-medium">
            {r.label}
          </span>
          <div
            role="radiogroup"
            aria-labelledby={`${q.id}-${r.id}`}
            className="grid grid-cols-3 gap-1.5"
          >
            {(q.values ?? []).map((v) => (
              <Choice
                key={v.id}
                label={v.label}
                selected={cur[r.id] === v.id}
                onClick={() => onChange({ ...((value as object) ?? {}), [r.id]: v.id })}
              />
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function Pairs({ q, value, onChange, ctx, cfg }: Props) {
  const likes = (ctx.answers.q_style_like as string[] | undefined) ?? []
  const pairs = pickPairs(cfg, likes, q.count ?? 3)
  const cur = Array.isArray(value) ? (value as (string | null)[]) : []
  const label = (id: string) => cfg.styles.find((s) => s.id === id)?.label ?? id
  return (
    <div className="space-y-3">
      {pairs.map((pair, i) => (
        <div
          key={i}
          role="radiogroup"
          aria-label={`Пара ${i + 1}`}
          className="grid grid-cols-2 gap-2 sm:max-w-xl"
        >
          {pair.map((s) => (
            <Choice
              key={s}
              image
              src={cfg.styles.find((x) => x.id === s)?.image}
              label={label(s)}
              selected={cur[i] === s}
              onClick={() => {
                const next = Array.from({ length: pairs.length }, (_, k) => cur[k] ?? null)
                next[i] = s
                onChange(next)
              }}
            />
          ))}
        </div>
      ))}
    </div>
  )
}

function Text({ q, value, onChange }: Props) {
  const v = typeof value === "string" ? value : ""
  const max = q.max_length ?? 2000
  return (
    <div className="space-y-1">
      <textarea
        aria-labelledby={`${q.id}-t`}
        value={v}
        maxLength={max}
        rows={5}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border border-input bg-transparent p-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
      />
      <p className="text-right text-xs text-muted-foreground">
        {v.length} / {max}
      </p>
    </div>
  )
}

const RENDER = {
  single: Single,
  multi: Multi,
  rank: Rank,
  palette: Palette,
  scale: Scale,
  people: People,
  rooms: Rooms,
  pairs: Pairs,
  text: Text,
}

export function QuestionView(props: Props) {
  const { q, value, onChange, error } = props
  const R = RENDER[q.type]
  const hasAutoOption = (q.options ?? []).some((o) => o.id === AUTO)
  const canAuto = !q.required && !hasAutoOption && q.type !== "text" && q.type !== "people"
  return (
    <fieldset className="space-y-3" data-question={q.id}>
      <legend id={`${q.id}-t`} className="text-base font-medium">
        {q.text}
        {q.required && <span className="text-muted-foreground"> *</span>}
      </legend>
      {q.hint && <p className="-mt-1 text-sm text-muted-foreground">{q.hint}</p>}
      <R {...props} value={value === AUTO ? undefined : value} />
      {canAuto && (
        <button
          type="button"
          aria-pressed={value === AUTO}
          onClick={() => onChange(value === AUTO ? undefined : AUTO)}
          className={cn(
            "rounded-full border px-3 py-1 text-sm",
            value === AUTO
              ? "border-primary bg-primary/5"
              : "text-muted-foreground hover:bg-muted/60",
          )}
        >
          На усмотрение дизайнера
        </button>
      )}
      {error && <p className="text-sm text-destructive">{error}</p>}
    </fieldset>
  )
}
