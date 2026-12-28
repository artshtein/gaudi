import { cn } from "@/lib/utils"

const STEPS = ["План", "Анкета", "ТЗ", "Концепция", "Проект"]

/** Шкала пути клиента (SPEC 5.2): 1 План, 2 Анкета, 3 ТЗ, 4 Концепция, 5 Проект. */
export function ProjectProgress({
  current,
  className,
  decorative,
}: {
  current: number
  className?: string
  decorative?: boolean
}) {
  return (
    <ol
      className={className ?? "flex flex-wrap gap-2 text-sm"}
      aria-label="Этапы проекта"
      aria-hidden={decorative || undefined}
    >
      {STEPS.map((label, i) => {
        const n = i + 1
        const state = n < current ? "done" : n === current ? "current" : "todo"
        return (
          <li
            key={label}
            aria-current={!decorative && state === "current" ? "step" : undefined}
            data-state={state}
            className={
              className
                ? undefined
                : cn(
                    "rounded-full border px-3 py-1",
                    state === "done" && "border-transparent bg-muted text-muted-foreground",
                    state === "current" && "border-primary font-medium",
                    state === "todo" && "text-muted-foreground",
                  )
            }
          >
            <span>{n}. </span>
            {label}
          </li>
        )
      })}
    </ol>
  )
}
