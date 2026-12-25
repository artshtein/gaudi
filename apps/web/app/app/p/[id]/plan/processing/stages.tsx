import { Check } from "lucide-react"

import s from "./stages.module.css"

const STAGES = [
  { id: "scale", label: "Масштаб" },
  { id: "walls", label: "Стены" },
  { id: "openings", label: "Двери и окна" },
  { id: "rooms", label: "Комнаты" },
] as const

export type Stage = (typeof STAGES)[number]["id"]

/** Этапы распознавания. stage: какой идёт сейчас; null, пока план ждёт очереди. */
export function Stages({ stage }: { stage: Stage | null }) {
  const now = STAGES.findIndex((x) => x.id === stage)
  return (
    <ol className={s.stages} aria-label="Этапы распознавания">
      {STAGES.map(({ id, label }, i) => (
        <li
          key={id}
          data-state={i < now ? "done" : i === now ? "current" : "next"}
          aria-current={i === now ? "step" : undefined}
        >
          <span className={s.mark}>
            <Check size={14} strokeWidth={2} aria-hidden />
          </span>
          {label}
          {i < now && <span className="sr-only">: готово</span>}
        </li>
      ))}
    </ol>
  )
}
