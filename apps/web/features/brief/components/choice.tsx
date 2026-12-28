"use client"

import { Box, Check, Plus } from "lucide-react"

import { cn } from "@/lib/utils"

import styles from "./question.module.css"

/**
 * Вариант ответа. Если в конфиге нет картинки, показываем заглушку.
 * Внешний вид настраивает фронтендер, логику выбора трогать не нужно.
 */
export function Choice({
  label,
  selected,
  onClick,
  image,
  src,
  role = "radio",
  disabled,
  badge,
  swatch,
}: {
  label: string
  selected: boolean
  onClick: () => void
  image?: boolean
  /** путь к картинке варианта из brief.yaml (поле image), без него плейсхолдер */
  src?: string | null
  role?: "radio" | "checkbox"
  disabled?: boolean
  badge?: string
  swatch?: string
}) {
  const Mark = selected ? Check : image && !disabled ? Plus : null
  return (
    <button
      type="button"
      role={role}
      aria-checked={selected}
      disabled={disabled && !selected}
      onClick={onClick}
      className={cn(styles.choice, image && styles.illustrated)}
    >
      {image &&
        (src ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={src} alt="" className={styles.picture} />
        ) : (
          <span className={styles.placeholder} aria-hidden>
            <Box size={28} strokeWidth={1.1} />
          </span>
        ))}
      {swatch && <span className={styles.swatch} style={{ background: swatch }} aria-hidden />}
      <span className={styles.label}>{label}</span>
      <span className={styles.mark}>
        {badge ?? (Mark && <Mark size={image ? 16 : 13} strokeWidth={2.2} aria-hidden />)}
      </span>
    </button>
  )
}
