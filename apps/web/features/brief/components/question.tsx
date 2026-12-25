"use client"

import { Check, Minus, Plus } from "lucide-react"
import { useId } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select } from "@/components/ui/select"
import { cn } from "@/lib/utils"

import {
  AUTO,
  childWithoutAge,
  pickPairs,
  visibleOptions,
  visibleRows,
  type Derived,
} from "../logic"
import type { BriefConfig, Option, Person, Question } from "../types"
import { Choice } from "./choice"
import { Photos } from "./photos"
import s from "./question.module.css"

export type Props = {
  q: Question
  value: unknown
  onChange: (v: unknown) => void
  ctx: { answers: Record<string, unknown>; plan: Record<string, unknown>; derived: Derived }
  cfg: BriefConfig
  error?: string
}

const grid = (images?: boolean) => (images ? s.imageGrid : s.grid)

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
    <div role="group" aria-labelledby={`${q.id}-t`} className={s.palette}>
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
          >
            <span className={s.color} style={{ background: o.hex }}>
              {on && <Check size={16} aria-hidden />}
            </span>
            {o.label}
          </button>
        )
      })}
    </div>
  )
}

function Scale({ q, value, onChange }: Props) {
  const images = q.images && q.options?.map((option) => option.image)
  return (
    <div className={cn(s.scale, images && s.visualScale)}>
      <div role="radiogroup" aria-labelledby={`${q.id}-t`}>
        {[1, 2, 3, 4, 5].map((n) => (
          <Button
            key={n}
            type="button"
            role="radio"
            aria-checked={value === n}
            aria-label={`${n} из 5`}
            className={s.control}
            onClick={() => onChange(n)}
          >
            {images && images[n - 1] && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={images[n - 1] ?? undefined} alt="" className={s.picture} />
            )}
            {n}
          </Button>
        ))}
      </div>
      <div className={s.range}>
        <span>{q.min_label}</span>
        <span>{q.max_label}</span>
      </div>
    </div>
  )
}

const ROLE_LABEL = { adult: "Взрослый", child: "Ребёнок", elderly: "Пожилой человек" } as const
const ADD_LABEL = { adult: "Взрослого", child: "Ребёнка", elderly: "Пожилого человека" } as const

function People({ value, onChange, error }: Props) {
  const list = Array.isArray(value) ? (value as Person[]) : []
  const id = useId()
  const upd = (i: number, patch: Partial<Person>) =>
    onChange(list.map((p, k) => (k === i ? { ...p, ...patch } : p)))
  return (
    <div>
      <ul>
        {list.map((p, i) => (
          <li key={i} className={s.person}>
            <span className={s.role}>{ROLE_LABEL[p.role]}</span>
            <label className={s.detail} htmlFor={`${id}-age-${i}`}>
              Возраст
              <Input
                id={`${id}-age-${i}`}
                inputMode="numeric"
                aria-invalid={!!error && p.role === "child" && p.age == null}
                value={p.age ?? ""}
                onChange={(e) => {
                  const n = parseInt(e.target.value, 10)
                  upd(i, { age: Number.isNaN(n) ? null : Math.min(120, Math.max(0, n)) })
                }}
              />
            </label>
            {p.role === "child" && (
              <div className={s.detail}>
                <label className="block" htmlFor={`${id}-g-${i}`}>
                  Пол
                </label>
                <Select
                  id={`${id}-g-${i}`}
                  value={p.gender ?? ""}
                  onValueChange={(value) => upd(i, { gender: (value || null) as Person["gender"] })}
                  items={[
                    { value: "", label: "Не важно" },
                    { value: "f", label: "Девочка" },
                    { value: "m", label: "Мальчик" },
                  ]}
                />
              </div>
            )}
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className={s.remove}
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
            className={s.control}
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
    <div className={s.rooms}>
      {rows.map((r) => (
        <div key={r.id} className={s.row}>
          <span id={`${q.id}-${r.id}`}>{r.label}</span>
          <div role="radiogroup" aria-labelledby={`${q.id}-${r.id}`}>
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
        <div key={i} role="radiogroup" aria-label={`Пара ${i + 1}`} className={s.pair}>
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
        className={s.text}
      />
      <p className={s.count}>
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
  photos: Photos,
}

export function QuestionView(props: Props) {
  const { q, value, onChange, error } = props
  const R = RENDER[q.type]
  const hasAutoOption = (q.options ?? []).some((o) => o.id === AUTO)
  const canAuto = !q.required && !hasAutoOption && !["text", "people", "photos"].includes(q.type)
  return (
    <fieldset className={s.question} data-question={q.id}>
      <legend id={`${q.id}-t`} className={s.title}>
        {q.text}
        {q.required && <span> *</span>}
      </legend>
      {q.hint && <p className={s.hint}>{q.hint}</p>}
      <R {...props} value={value === AUTO && !hasAutoOption ? undefined : value} />
      {canAuto && (
        <button
          type="button"
          aria-pressed={value === AUTO}
          onClick={() => onChange(value === AUTO ? undefined : AUTO)}
          className={cn(s.control, s.auto)}
        >
          {value === AUTO && <Check size={15} aria-hidden />}
          На усмотрение дизайнера
        </button>
      )}
      {error && (
        <p className={s.error} role="alert">
          {q.type === "people" && childWithoutAge(value) ? "Укажите возраст ребёнка" : error}
        </p>
      )}
    </fieldset>
  )
}
