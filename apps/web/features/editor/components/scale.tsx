"use client"

import { useEffect, useState } from "react"
import { toast } from "sonner"

import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

import {
  MAX_SPAN,
  MIN_WALL,
  bounds,
  scaleByWall,
  totalArea,
  wallLength,
  type Wall,
} from "../geometry"
import { innerSpan, scaleByInner } from "../geometry/inner"
import { useEditor } from "../model/store"
import s from "./editor-ui.module.css"

const FIELD = "wall-real-length"

/** Масштаб всего плана по одной стене. Применяется только явно: по кнопке или Enter. */
export function ScaleForm({ wall, onSame }: { wall: Wall; onSame: () => void }) {
  const model = useEditor((x) => x.model)
  const span = model && innerSpan(model, wall.id)
  const length = span?.length ?? wallLength(wall)
  const [value, setValue] = useState(String(length))
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    setValue(String(length))
    setError(null)
  }, [wall.id, length])

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const model = useEditor.getState().model
    if (!model) return
    const n = Math.round(Number(value.replace(/\s/g, "").replace(",", ".")))
    if (!Number.isFinite(n) || n < MIN_WALL || n > MAX_SPAN)
      return setError("Введите длину в миллиметрах, от 100 до 50 000")
    if (n === length) {
      onSame()
      toast("Длина совпала, план не изменился")
      return
    }
    const next = (span ? scaleByInner : scaleByWall)(model, wall.id, n)
    const b = bounds(next)
    if (Math.max(b.w, b.h) > MAX_SPAN)
      return setError("Квартира получится больше 50 м. Проверьте длину стены")
    useEditor.getState().apply(next)
    const area = totalArea(next).toFixed(2).replace(".", ",")
    toast.success(`План пересчитали. Площадь помещений: ${area} м²`)
  }

  return (
    <form className={`${s.scale} rounded-md bg-muted p-2`} onSubmit={submit} noValidate>
      <p className="text-sm font-medium">Масштаб всего плана</p>
      <p id={`${FIELD}-hint`} className="text-xs text-muted-foreground">
        Знаете длину этой стены? Введите её, и остальные размеры пересчитаются.{" "}
        {span
          ? `Меряем внутри помещения «${span.roomName}», от стены до стены.`
          : "Меряем по оси: между серединами соседних стен."}
      </p>
      <Label htmlFor={FIELD} className="text-xs text-muted-foreground">
        Настоящая длина этой стены, мм
      </Label>
      <Input
        id={FIELD}
        inputMode="numeric"
        autoComplete="off"
        value={value}
        aria-invalid={!!error}
        aria-describedby={error ? `${FIELD}-error` : `${FIELD}-hint`}
        onChange={(e) => {
          setValue(e.target.value)
          setError(null)
        }}
      />
      {error && (
        <p id={`${FIELD}-error`} role="status" className="text-xs text-destructive">
          {error}
        </p>
      )}
      <button type="submit">Пересчитать план</button>
    </form>
  )
}

/** Распознавание не нашло масштаб: просим клиента задать его по одной стене. */
export function ScaleNotice({ onConfirm }: { onConfirm: () => void }) {
  const wallSelected = useEditor((x) => x.selection?.kind === "wall")
  return (
    <div className={s.notice} role="status" data-testid="scale-notice">
      <p>
        <span className="font-medium">
          Размеры на плане примерные: масштаба в файле не нашлось.
        </span>{" "}
        {wallSelected
          ? "Введите настоящую длину выбранной стены."
          : "Выберите на плане стену, длину которой знаете."}
      </p>
      <div>
        {wallSelected && (
          <button
            type="button"
            onClick={() => {
              const el = document.getElementById(FIELD) as HTMLInputElement | null
              el?.focus()
              el?.select()
            }}
          >
            Ввести длину
          </button>
        )}
        <button type="button" onClick={onConfirm}>
          Размеры верные
        </button>
      </div>
    </div>
  )
}
