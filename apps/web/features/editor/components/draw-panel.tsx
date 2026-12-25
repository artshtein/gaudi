"use client"

import { useEffect, useRef } from "react"

import { MAX_SPAN, MIN_WALL } from "../geometry"
import s from "./editor-ui.module.css"

export type Typed = { length: string; angle: string }
export const EMPTY: Typed = { length: "", angle: "" }

const num = (v: string) => (v.trim() ? Number(v.replace(/\s/g, "").replace(",", ".")) : NaN)

/** Числа из полей. null: поле пустое, NaN: в поле ошибка. */
export function parseTyped(t: Typed): { length: number | null; angle: number | null } {
  const length = Math.round(num(t.length))
  const angle = num(t.angle)
  return {
    length: !t.length.trim() ? null : length >= MIN_WALL && length <= MAX_SPAN ? length : NaN,
    angle: !t.angle.trim() ? null : Math.abs(angle) <= 360 ? angle : NaN,
  }
}

/** Подсказка поверх чертежа: что сделать следующим кликом. */
export function DrawHint({ children }: { children: React.ReactNode }) {
  return (
    <div className={s.panel}>
      <p role="status">{children}</p>
    </div>
  )
}

/**
 * Длина и угол следующей стены. Поле само фокус не забирает, чтобы работали горячие клавиши:
 * как в CAD, первая же набранная цифра попадает в «Длину».
 */
export function WallEntry({
  typed,
  aimAngle,
  onChange,
  onSubmit,
  onCancel,
}: {
  typed: Typed
  aimAngle: number
  onChange: (t: Typed) => void
  onSubmit: () => void
  onCancel: () => void
}) {
  const lengthRef = useRef<HTMLInputElement>(null)
  const change = useRef(onChange)
  useEffect(() => {
    change.current = onChange
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (e.ctrlKey || e.metaKey || e.altKey || !/^\d$/.test(e.key)) return
      if (t.closest('input, textarea, [role="combobox"], [role="listbox"]')) return
      e.preventDefault()
      change.current({ ...EMPTY, length: e.key })
      lengthRef.current?.focus()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  const { length, angle } = parseTyped(typed)
  const badLength = Number.isNaN(length)
  const badAngle = Number.isNaN(angle)
  return (
    <form
      className={s.panel}
      aria-label="Размеры новой стены"
      noValidate
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit()
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") onCancel()
      }}
    >
      <label className={s.field}>
        Длина, мм
        <input
          ref={lengthRef}
          inputMode="numeric"
          autoComplete="off"
          value={typed.length}
          aria-invalid={badLength}
          aria-describedby="wall-entry-hint"
          onChange={(e) => onChange({ ...typed, length: e.target.value })}
        />
      </label>
      <label className={s.field}>
        Угол, °
        <input
          inputMode="decimal"
          autoComplete="off"
          value={typed.angle}
          placeholder={String(aimAngle)}
          aria-invalid={badAngle}
          aria-describedby="wall-entry-hint"
          onChange={(e) => onChange({ ...typed, angle: e.target.value })}
        />
      </label>
      <button type="submit" className={s.submit} disabled={length === null}>
        Поставить стену
      </button>
      <p id="wall-entry-hint" className={s.wide} aria-live="polite">
        {badLength
          ? "Длина от 100 до 50 000 мм"
          : badAngle
            ? "Угол от -360 до 360°"
            : "Угол: 0 вправо, 90 вверх. Enter ставит, Esc отменяет."}
      </p>
    </form>
  )
}
