"use client"

import { useEffect, useId, useState } from "react"

import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect } from "@/components/ui/native-select"

/** Число в мм: применяется по Enter или при уходе с поля. */
export function NumField({
  label,
  value,
  onCommit,
  min,
  max,
  step = 10,
  suffix = "мм",
  disabled,
}: {
  label: string
  value: number
  onCommit: (v: number) => void
  min?: number
  max?: number
  step?: number
  suffix?: string
  disabled?: boolean
}) {
  const id = useId()
  const [v, setV] = useState(String(value))
  useEffect(() => setV(String(value)), [value])
  const commit = () => {
    const n = Number(v.replace(",", "."))
    if (!Number.isFinite(n) || (min != null && n < min) || (max != null && n > max))
      return setV(String(value))
    if (n !== value) onCommit(n)
  }
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
        {suffix ? `, ${suffix}` : ""}
      </Label>
      <Input
        id={id}
        inputMode="decimal"
        value={v}
        step={step}
        disabled={disabled}
        onChange={(e) => setV(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && commit()}
      />
    </div>
  )
}

export function SelectField<T extends string>({
  label,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string
  value: T
  options: Record<T, string> | [T, string][]
  onChange: (v: T) => void
  disabled?: boolean
}) {
  const id = useId()
  const entries = Array.isArray(options) ? options : (Object.entries(options) as [T, string][])
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      <NativeSelect
        id={id}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value as T)}
      >
        {entries.map(([k, l]) => (
          <option key={k} value={k}>
            {l}
          </option>
        ))}
      </NativeSelect>
    </div>
  )
}

export function TextField({
  label,
  value,
  onCommit,
}: {
  label: string
  value: string
  onCommit: (v: string) => void
}) {
  const id = useId()
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value])
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      <Input
        id={id}
        value={v}
        onChange={(e) => setV(e.target.value)}
        onBlur={() => v.trim() && v !== value && onCommit(v.trim())}
        onKeyDown={(e) => e.key === "Enter" && v.trim() && onCommit(v.trim())}
      />
    </div>
  )
}
