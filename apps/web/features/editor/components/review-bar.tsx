"use client"

import { ArrowLeft, ArrowRight } from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import { toast } from "sonner"

import { Select } from "@/components/ui/select"

import {
  OPENING_LABELS,
  ROOM_LABELS,
  recompute,
  type Issue,
  type Model,
  type OpeningType,
} from "../geometry"
import { convertOpening, fixesFor, unsure } from "../geometry/fixes"
import { useEditor } from "../model/store"
import ui from "./editor-ui.module.css"

export type Place = { key: string; code: string; message: string; id: string }

/** Места с адресом на плане: ошибки, сомнительные проёмы распознавания, предупреждения. */
export function placesOf(model: Model | null, issues: Issue[]): Place[] {
  if (!model) return []
  const known = new Set(
    [...model.walls, ...model.openings, ...model.rooms, ...model.fixed].map((x) => x.id),
  )
  const at = (level: Issue["level"]) =>
    issues.flatMap((i) =>
      i.level === level && i.element_id && known.has(i.element_id)
        ? [{ key: `${i.code}:${i.element_id}`, code: i.code, message: i.message, id: i.element_id }]
        : [],
    )
  const doubts = unsure(model).map((o) => ({
    key: `opening_unsure:${o.id}`,
    code: "opening_unsure",
    message: "Что здесь на самом деле?",
    id: o.id,
  }))
  return [...at("error"), ...doubts, ...at("warning")]
}

const TYPES: OpeningType[] = ["door", "window", "balcony_door", "arch"]

type ActionsProps = { model: Model; place: Place; onWallFixed: () => void }

function Actions({ model, place, onWallFixed }: ActionsProps) {
  const { apply } = useEditor.getState()
  if (place.code === "opening_unsure") {
    const o = model.openings.find((x) => x.id === place.id)
    if (!o) return null
    return TYPES.map((type) => (
      <button
        key={type}
        type="button"
        aria-pressed={o.type === type}
        onClick={() =>
          apply({
            ...model,
            openings: model.openings.map((x) => (x.id === o.id ? convertOpening(x, type) : x)),
          })
        }
      >
        {OPENING_LABELS[type]}
      </button>
    ))
  }
  const r = model.rooms.find((x) => x.id === place.id)
  if (place.code === "room_untyped" && r)
    return (
      <Select
        aria-label="Тип помещения"
        className={ui.pick}
        value={r.type}
        onValueChange={(next) => {
          const type = next as typeof r.type
          const name = r.name === ROOM_LABELS[r.type] ? ROOM_LABELS[type] : r.name
          apply(
            recompute({
              ...model,
              rooms: model.rooms.map((x) => (x.id === r.id ? { ...x, type, name } : x)),
            }),
          )
        }}
        items={Object.entries(ROOM_LABELS).map(([value, label]) => ({
          value,
          label: value === "other" ? "Выберите тип" : label,
        }))}
      />
    )
  if (place.code === "wet_no_riser")
    return (
      <button
        type="button"
        onClick={() => {
          useEditor.getState().set({ fixedType: "riser_sewer" })
          useEditor.getState().setTool("fixed")
          toast("Нажмите на плане место, где проходит стояк")
        }}
      >
        Отметить стояк
      </button>
    )
  return fixesFor(model, { code: place.code, element_id: place.id }).map((f) => (
    <button
      key={f.label}
      type="button"
      onClick={() => {
        apply(f.apply(model))
        if (place.code.startsWith("wall_")) onWallFixed()
      }}
    >
      {f.label}
    </button>
  ))
}

/** Обход замечаний по одному: план показывает место, рядом исправления в одно нажатие. */
export function ReviewBar({
  onShow,
  onWallFixed,
}: {
  onShow: (id: string) => void
  onWallFixed: () => void
}) {
  const model = useEditor((s) => s.model)
  const issues = useEditor((s) => s.issues)
  const places = useMemo(() => placesOf(model, issues), [model, issues])
  // null: обход не начат, план не двигаем, пока клиент сам не попросит
  const [index, setIndex] = useState<number | null>(null)
  const place = index === null ? undefined : places[Math.min(index, places.length - 1)]

  const key = place?.key
  const id = place?.id
  useEffect(() => {
    if (id) onShow(id)
    // показываем при смене места, а не при каждой правке
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, id])

  if (!model || (!places.length && index === null)) return null
  if (!places.length)
    return (
      <div className={ui.bar} role="status">
        <p>Отмеченных мест не осталось. Сверьте размеры и подтвердите план.</p>
      </div>
    )
  if (!place)
    return (
      <div className={ui.bar} role="group" aria-label="Проверка плана">
        <p>Мест, которые нужно проверить: {places.length}</p>
        <div className={ui.barActions}>
          <button type="button" onClick={() => setIndex(0)}>
            Проверить по одному
          </button>
        </div>
      </div>
    )
  const now = places.indexOf(place)
  const step = (d: number) => setIndex((now + d + places.length) % places.length)
  return (
    <div className={ui.bar} role="group" aria-label="Проверка плана">
      <div className={ui.barNav}>
        <button type="button" aria-label="Предыдущее место" onClick={() => step(-1)}>
          <ArrowLeft size={17} aria-hidden />
        </button>
        <span>
          {now + 1} из {places.length}
        </span>
        <button type="button" aria-label="Следующее место" onClick={() => step(1)}>
          <ArrowRight size={17} aria-hidden />
        </button>
      </div>
      <p aria-live="polite">{place.message}</p>
      <div className={ui.barActions}>
        <Actions model={model} place={place} onWallFixed={onWallFixed} />
      </div>
    </div>
  )
}
