"use client"

import { ImageIcon } from "lucide-react"

import { cn } from "@/lib/utils"

/**
 * Вариант ответа. Картинки в MVP плейсхолдеры (docs/BRIEF.md, принцип 4), подпись понятна без них.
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
  return (
    <button
      type="button"
      role={role}
      aria-checked={selected}
      disabled={disabled && !selected}
      onClick={onClick}
      className={cn(
        "relative flex rounded-lg border text-left text-sm transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
        image ? "flex-col overflow-hidden" : "items-center gap-2 px-3 py-2.5",
        selected ? "border-primary bg-primary/5 ring-1 ring-primary" : "hover:bg-muted/60",
        disabled && !selected && "opacity-40",
      )}
    >
      {image &&
        (src ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={src} alt="" className="aspect-[4/3] w-full object-cover" />
        ) : (
          <span className="flex aspect-[4/3] w-full items-center justify-center bg-muted text-muted-foreground">
            <ImageIcon className="size-6" aria-hidden />
          </span>
        ))}
      {swatch && (
        <span
          className="size-5 shrink-0 rounded-full border"
          style={{ background: swatch }}
          aria-hidden
        />
      )}
      <span className={cn(image && "px-3 py-2")}>{label}</span>
      {badge && (
        <span className="absolute top-1.5 right-1.5 flex size-5 items-center justify-center rounded-full bg-primary text-xs text-primary-foreground">
          {badge}
        </span>
      )}
    </button>
  )
}
