"use client"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Choice } from "@/features/brief/components/choice"
import type { Schemas } from "@/lib/http"
import { cn } from "@/lib/utils"

export function ConflictCard({
  c,
  onPick,
  disabled,
}: {
  c: Schemas["ConflictOut"]
  onPick: (optionId: string) => void
  disabled?: boolean
}) {
  return (
    <Card
      data-conflict={c.id}
      className={cn(
        c.level === "conflict" ? "border-amber-500/60" : "border-border",
        c.chosen && "opacity-90",
      )}
    >
      <CardHeader>
        <CardTitle className="text-base">
          {c.level === "conflict" ? "Не сходится: " : "Обратите внимание: "}
          {c.title}
        </CardTitle>
        <CardDescription>{c.text}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">{c.why}</p>
        <div
          role="radiogroup"
          aria-label={`Решение: ${c.title}`}
          className="grid gap-2 sm:grid-cols-3"
        >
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
      </CardContent>
    </Card>
  )
}
