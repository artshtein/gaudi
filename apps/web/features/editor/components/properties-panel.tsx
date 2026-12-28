"use client"

import { Button } from "@/components/ui/button"

import {
  FIXED_LABELS,
  OPENING_LABELS,
  ROOM_LABELS,
  WALL_KIND_LABELS,
  recompute,
  setWallLength,
  totalArea,
  wallLength,
  type Fixed,
  type Model,
  type Opening,
  type Room,
  type Wall,
} from "../geometry"
import { convertOpening } from "../geometry/fixes"
import { useEditor } from "../model/store"
import ui from "./editor-ui.module.css"
import { NumField, SelectField, TextField } from "./fields"
import { ScaleForm } from "./scale"

const SWING = {
  left_in: "Петли слева, внутрь",
  right_in: "Петли справа, внутрь",
  left_out: "Петли слева, наружу",
  right_out: "Петли справа, наружу",
  sliding: "Раздвижная",
  none: "Без полотна",
} as const

export function PropertiesPanel({
  readOnly,
  onScaleConfirmed,
}: {
  readOnly?: boolean
  onScaleConfirmed: () => void
}) {
  const model = useEditor((s) => s.model)
  const selection = useEditor((s) => s.selection)
  const { apply, select, setTool } = useEditor.getState()
  if (!model) return null

  const upd = <K extends "walls" | "openings" | "rooms" | "fixed">(
    key: K,
    id: string,
    patch: Partial<Model[K][number]>,
  ) =>
    apply(
      recompute({
        ...model,
        [key]: (model[key] as { id: string }[]).map((x) => (x.id === id ? { ...x, ...patch } : x)),
      }),
    )

  const remove = () => {
    if (!selection) return
    const s = selection
    if (s.kind === "wall") {
      apply(
        recompute({
          ...model,
          walls: model.walls.filter((w) => w.id !== s.id),
          openings: model.openings.filter((o) => o.wall_id !== s.id),
        }),
      )
    } else {
      const key = s.kind === "opening" ? "openings" : s.kind === "room" ? "rooms" : "fixed"
      apply({ ...model, [key]: (model[key] as { id: string }[]).filter((x) => x.id !== s.id) })
    }
    select(null)
  }

  const disabled = readOnly
  let body: React.ReactNode

  if (selection?.kind === "wall") {
    const w = model.walls.find((x) => x.id === selection.id) as Wall | undefined
    if (!w) return null
    const L = wallLength(w)
    body = (
      <>
        <h3 className="font-medium">Стена</h3>
        <NumField
          label="Длина по оси"
          value={L}
          min={100}
          max={50000}
          disabled={disabled}
          onCommit={(v) => apply(setWallLength(model, w.id, Math.round(v)))}
        />
        {!disabled && <ScaleForm wall={w} onSame={onScaleConfirmed} />}
        <NumField
          label="Толщина"
          value={w.thickness}
          min={50}
          max={800}
          disabled={disabled}
          // введена руками: больше не догадка распознавания, масштаб её не меняет
          onCommit={(v) => upd("walls", w.id, { thickness: Math.round(v), confidence: null })}
        />
        <SelectField
          label="Тип"
          value={w.kind}
          options={WALL_KIND_LABELS}
          disabled={disabled}
          onChange={(kind) => upd("walls", w.id, { kind })}
        />
        <SelectField
          label="Несущая"
          value={w.load_bearing}
          options={{ yes: "Да", no: "Нет", unknown: "Не знаю" }}
          disabled={disabled}
          onChange={(load_bearing) => upd("walls", w.id, { load_bearing })}
        />
      </>
    )
  } else if (selection?.kind === "opening") {
    const o = model.openings.find((x) => x.id === selection.id) as Opening | undefined
    if (!o) return null
    const w = model.walls.find((x) => x.id === o.wall_id)
    body = (
      <>
        <h3 className="font-medium">{OPENING_LABELS[o.type]}</h3>
        <SelectField
          label="Что это"
          value={o.type}
          options={OPENING_LABELS}
          disabled={disabled}
          onChange={(type) => upd("openings", o.id, convertOpening(o, type))}
        />
        <NumField
          label="Ширина"
          value={o.width}
          min={300}
          max={4000}
          disabled={disabled}
          onCommit={(v) => upd("openings", o.id, { width: Math.round(v) })}
        />
        <NumField
          label={o.type === "window" ? "Высота окна (h ок)" : "Высота проёма (h пр)"}
          value={o.height}
          min={300}
          max={3500}
          disabled={disabled}
          onCommit={(v) => upd("openings", o.id, { height: Math.round(v) })}
        />
        {o.type === "window" && (
          <NumField
            label="Подоконник от пола (h под)"
            value={o.sill_height}
            min={0}
            max={2000}
            disabled={disabled}
            onCommit={(v) => upd("openings", o.id, { sill_height: Math.round(v) })}
          />
        )}
        <NumField
          label="От начала стены"
          value={o.offset}
          min={0}
          max={w ? wallLength(w) : 50000}
          disabled={disabled}
          onCommit={(v) => upd("openings", o.id, { offset: Math.round(v) })}
        />
        {(o.type === "door" || o.type === "balcony_door") && (
          <SelectField
            label="Открывание"
            value={o.swing}
            options={SWING}
            disabled={disabled}
            onChange={(swing) => upd("openings", o.id, { swing })}
          />
        )}
      </>
    )
  } else if (selection?.kind === "room") {
    const r = model.rooms.find((x) => x.id === selection.id) as Room | undefined
    if (!r) return null
    body = (
      <>
        <h3 className="font-medium">Помещение</h3>
        <SelectField
          label="Тип"
          value={r.type}
          options={ROOM_LABELS}
          disabled={disabled}
          onChange={(type) =>
            upd("rooms", r.id, {
              type,
              name: r.name === ROOM_LABELS[r.type] ? ROOM_LABELS[type] : r.name,
            })
          }
        />
        {!disabled && (
          <TextField
            label="Название на плане"
            value={r.name}
            onCommit={(name) => upd("rooms", r.id, { name })}
          />
        )}
        <p className="text-sm">Площадь: {r.area_m2?.toFixed(2).replace(".", ",")} м²</p>
        {!disabled && (
          <div className="hidden md:block">
            <button type="button" className={ui.link} onClick={() => setTool("zone")}>
              Разделить на зоны
            </button>
          </div>
        )}
      </>
    )
  } else if (selection?.kind === "fixed") {
    const f = model.fixed.find((x) => x.id === selection.id) as Fixed | undefined
    if (!f) return null
    body = (
      <>
        <h3 className="font-medium">{FIXED_LABELS[f.type]}</h3>
        <SelectField
          label="Что это"
          value={f.type}
          options={FIXED_LABELS}
          disabled={disabled}
          onChange={(type) => upd("fixed", f.id, { type })}
        />
        <NumField
          label="Ширина"
          value={f.size.w}
          min={50}
          max={3000}
          disabled={disabled}
          onCommit={(v) => upd("fixed", f.id, { size: { ...f.size, w: Math.round(v) } })}
        />
        <NumField
          label="Глубина"
          value={f.size.d}
          min={50}
          max={3000}
          disabled={disabled}
          onCommit={(v) => upd("fixed", f.id, { size: { ...f.size, d: Math.round(v) } })}
        />
        <SelectField
          label="Поворот"
          value={String(f.rotation) as "0"}
          disabled={disabled}
          options={
            [
              ["0", "0°"],
              ["90", "90°"],
            ] as ["0", string][]
          }
          onChange={(v) => upd("fixed", f.id, { rotation: Number(v) })}
        />
      </>
    )
  } else {
    const u = model.meta.underlay
    body = (
      <>
        <h3 className="font-medium">Квартира</h3>
        <p className="text-sm">
          Площадь помещений: {totalArea(model).toFixed(2).replace(".", ",")} м²
        </p>
        <NumField
          label="Высота потолка от чернового пола"
          value={model.meta.ceiling_height}
          min={2000}
          max={5000}
          disabled={disabled}
          onCommit={(v) =>
            apply({ ...model, meta: { ...model.meta, ceiling_height: Math.round(v) } })
          }
        />
        <NumField
          label="Площадь по документам"
          suffix="м²"
          step={0.1}
          value={model.meta.declared_area_m2 ?? 0}
          min={0}
          max={1000}
          disabled={disabled}
          onCommit={(v) =>
            apply({ ...model, meta: { ...model.meta, declared_area_m2: v || null } })
          }
        />
        {u && !disabled && (
          <div className="space-y-2 rounded-md bg-muted p-2">
            <p className="text-xs font-medium">Подложка</p>
            <NumField
              label="Ширина подложки"
              value={u.width_mm}
              min={1000}
              max={60000}
              onCommit={(v) =>
                apply({
                  ...model,
                  meta: { ...model.meta, underlay: { ...u, width_mm: Math.round(v) } },
                })
              }
            />
            <NumField
              label="Прозрачность"
              suffix="%"
              step={10}
              value={Math.round(u.opacity * 100)}
              min={0}
              max={100}
              onCommit={(v) =>
                apply({ ...model, meta: { ...model.meta, underlay: { ...u, opacity: v / 100 } } })
              }
            />
          </div>
        )}
        <p className="text-xs text-muted-foreground">
          Выберите стену, проём или помещение, чтобы поправить размеры.
        </p>
        {!disabled && model.walls.length > 0 && (
          <p className="text-xs text-muted-foreground">
            Все размеры не сходятся с документами? Выберите стену, длину которой знаете: по ней
            пересчитаем весь план.
          </p>
        )}
      </>
    )
  }

  return (
    <div className="space-y-3">
      {body}
      {selection && !disabled && (
        <Button variant="destructive" size="sm" onClick={remove}>
          Удалить
        </Button>
      )}
    </div>
  )
}
