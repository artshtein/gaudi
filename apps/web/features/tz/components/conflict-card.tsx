"use client"

import { Check, CircleAlert, Info } from "lucide-react"

import { Choice } from "@/features/brief/components/choice"
import type { Schemas } from "@/lib/http"

import s from "./tz.module.css"

export function ConflictCard({
  c,
  onPick,
  disabled,
}: {
  c: Schemas["ConflictOut"]
  onPick: (optionId: string) => void
  disabled?: boolean
}) {
  const Icon = c.level === "conflict" ? CircleAlert : Info
  return (
    <section data-conflict={c.id} className={s.conflict}>
      <h4>
        {c.chosen ? <Check aria-label="Решение выбрано" /> : <Icon aria-hidden />}
        <span>
          {c.level === "warning" && "Обратите внимание. "}
          {c.title}
        </span>
      </h4>
      <p>{c.text}</p>
      <p>{c.why}</p>
      <div role="radiogroup" aria-label={`Решение: ${c.title}`} className={s.options}>
        {c.options.map((o) => (
          <Choice
            key={o.id}
            label={o.label}
            selected={c.chosen === o.id}
            disabled={disabled}
            onClick={() => onPick(o.id)}
          />
        ))}
      </div>
    </section>
  )
}
