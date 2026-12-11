"use client"

import { ImageIcon } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import type { Schemas } from "@/lib/http"
import { cn } from "@/lib/utils"

const MATERIALS: [keyof Schemas["ConceptMaterials"], string][] = [
  ["floor", "Пол"],
  ["walls", "Стены"],
  ["kitchen_fronts", "Кухня"],
  ["backsplash", "Фартук"],
  ["bath_tile", "Санузел"],
  ["textile", "Текстиль"],
  ["metal", "Металл"],
]

/** Коллаж: в MVP плейсхолдер, выноски материалов рисуем поверх по координатам из данных. */
export function Collage({ c }: { c: Schemas["Collage"] }) {
  return (
    <figure className="relative aspect-[4/3] w-full overflow-hidden rounded-md bg-muted">
      {c.image ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={c.image} alt={c.title} className="size-full object-cover" />
      ) : (
        <span className="flex size-full items-center justify-center text-muted-foreground">
          <ImageIcon className="size-8" aria-hidden />
        </span>
      )}
      {c.callouts.map((k, i) => (
        <span
          key={i}
          className="absolute max-w-[45%] rounded bg-background/90 px-1.5 py-0.5 text-[11px] leading-tight shadow-sm"
          // сдвиг пропорционален координате: подпись у левого края растёт вправо, у правого влево
          style={{
            left: `${k.x * 100}%`,
            top: `${k.y * 100}%`,
            transform: `translate(-${k.x * 100}%, -50%)`,
          }}
        >
          {k.label}
        </span>
      ))}
      <figcaption className="absolute bottom-1.5 left-1.5 rounded bg-background/90 px-1.5 text-xs font-medium">
        {c.title}
      </figcaption>
    </figure>
  )
}

export function ConceptCard({
  c,
  chosen,
  onSelect,
  busy,
}: {
  c: Schemas["ConceptOut"]
  chosen: boolean
  onSelect: () => void
  busy?: boolean
}) {
  const [shown, setShown] = useState(0)
  return (
    <Card data-concept={c.slug} className={cn("h-full", chosen && "ring-2 ring-primary")}>
      <CardHeader>
        <CardTitle>{c.name}</CardTitle>
        <p className="text-sm text-muted-foreground">{c.mood.join(", ")}</p>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-2">
          <Collage c={c.collages[shown]} />
          <div className="grid grid-cols-4 gap-1" role="tablist" aria-label="Коллажи">
            {c.collages.map((col, i) => (
              <button
                key={col.room}
                type="button"
                role="tab"
                aria-selected={i === shown}
                onClick={() => setShown(i)}
                className={cn(
                  "truncate rounded border px-1 py-1 text-xs",
                  i === shown ? "border-primary" : "text-muted-foreground",
                )}
              >
                {col.title}
              </button>
            ))}
          </div>
        </div>
        <ul
          className="grid gap-1"
          style={{ gridTemplateColumns: `repeat(${c.palette.length}, minmax(0, 1fr))` }}
          aria-label="Палитра"
        >
          {c.palette.map((p) => (
            <li
              key={p.hex}
              className="flex min-w-0 flex-col items-center gap-1 text-center text-[11px] leading-tight"
            >
              <span
                className="size-9 rounded-full border"
                style={{ background: p.hex }}
                aria-hidden
              />
              <span>{p.name}</span>
              <span className="break-all text-muted-foreground">
                {p.code.replace("NCS S ", "")}
              </span>
            </li>
          ))}
        </ul>
        <p className="text-sm">{c.description}</p>
        <dl className="grid grid-cols-[5.5rem_1fr] gap-x-2 gap-y-1 text-sm">
          {MATERIALS.map(([k, l]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">{l}</dt>
              <dd>{c.materials[k]}</dd>
            </div>
          ))}
        </dl>
        {c.why.length > 0 && (
          <div className="rounded-md bg-muted p-3 text-sm">
            <p className="font-medium">Почему мы это предложили</p>
            <ul className="mt-1 list-disc pl-5">
              {c.why.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
      <CardFooter>
        <Button
          className="w-full"
          variant={chosen ? "secondary" : "default"}
          disabled={busy}
          onClick={onSelect}
        >
          {chosen ? "Вы выбрали эту" : "Выбрать эту концепцию"}
        </Button>
      </CardFooter>
    </Card>
  )
}
