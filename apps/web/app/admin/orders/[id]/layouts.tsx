"use client"

import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { useRegenerate } from "@/features/admin/model/hooks"
import { errorMessage, type Schemas } from "@/lib/http"

import s from "../../admin.module.css"

type Room = Schemas["LayoutRoomOut"]
type Option = Schemas["LayoutOptionOut"]
type Gap = Schemas["LayoutGapOut"]

const WALL = 120 // толщина контура на рисунке, мм

// t на сторонах отсчитан по часовой стрелке от угла комнаты, как в generator/geom.py
function gapLine(room: Room, g: Gap) {
  const o = WALL / 2
  if (g.side === "N") return { x1: g.start, x2: g.end, y1: -o, y2: -o }
  if (g.side === "E") return { x1: room.w + o, x2: room.w + o, y1: g.start, y2: g.end }
  if (g.side === "S")
    return { x1: room.w - g.start, x2: room.w - g.end, y1: room.h + o, y2: room.h + o }
  return { x1: -o, x2: -o, y1: room.h - g.start, y2: room.h - g.end }
}

function Sketch({ room, option, legend }: { room: Room; option: Option; legend: string[] }) {
  return (
    <svg
      viewBox={`${-WALL} ${-WALL} ${room.w + 2 * WALL} ${room.h + 2 * WALL}`}
      className={s.sketch}
      aria-hidden="true"
    >
      <rect
        x={-WALL / 2}
        y={-WALL / 2}
        width={room.w + WALL}
        height={room.h + WALL}
        strokeWidth={WALL}
        data-part="wall"
      />
      {room.gaps.map((g, i) => (
        <line key={i} {...gapLine(room, g)} strokeWidth={WALL} data-part={g.kind} />
      ))}
      {option.items.map((it, i) => (
        <g key={i}>
          <rect x={it.x} y={it.y} width={it.w} height={it.h} data-part="item" />
          <text x={it.x + it.w / 2} y={it.y + it.h / 2}>
            {legend.indexOf(it.label) + 1}
          </text>
        </g>
      ))}
    </svg>
  )
}

export function Layouts({
  orderId,
  rooms,
  disabled,
}: {
  orderId: string
  rooms: Room[]
  disabled: boolean
}) {
  const regen = useRegenerate(orderId)
  const [picks, setPicks] = useState<Record<string, string>>({})
  const changed = rooms.filter((r) => picks[r.room_id] && picks[r.room_id] !== r.chosen)

  const apply = () => {
    // закреплённое раньше остаётся, иначе вторая правка отменит первую
    const layout_picks = Object.fromEntries(
      rooms
        .filter((r) => r.picked || changed.includes(r))
        .map((r) => [r.room_id, picks[r.room_id] ?? r.chosen]),
    )
    regen.mutate(
      { layout_picks },
      {
        onSuccess: () => toast.success("Генерация запущена"),
        onError: (e) => toast.error(errorMessage(e)),
      },
    )
  }

  if (rooms.length === 0) return null
  return (
    <div className={s.block}>
      <h3 className="font-medium">Расстановка по комнатам</h3>
      <div className={s.layouts}>
        {rooms.map((room) => {
          const legend = [...new Set(room.options.flatMap((o) => o.items.map((i) => i.label)))]
          return (
            <fieldset key={room.room_id} disabled={disabled || regen.isPending}>
              <legend>{room.name}</legend>
              <div className={s.options}>
                {room.options.map((o, i) => (
                  <label key={o.id} className={s.option}>
                    <input
                      type="radio"
                      name={`layout-${room.room_id}`}
                      checked={(picks[room.room_id] ?? room.chosen) === o.id}
                      onChange={() => setPicks((p) => ({ ...p, [room.room_id]: o.id }))}
                    />
                    <Sketch room={room} option={o} legend={legend} />
                    <span>
                      Вариант {i + 1}
                      {o.id === room.chosen && ", в проекте"}
                    </span>
                    {o.dropped.length > 0 && <small>Не помещается: {o.dropped.join(", ")}</small>}
                  </label>
                ))}
              </div>
              <p className="text-sm text-muted-foreground">
                {legend.map((l, i) => `${i + 1} ${l}`).join(", ")}
              </p>
            </fieldset>
          )
        })}
      </div>
      {!disabled && (
        <Button
          variant="outline"
          disabled={changed.length === 0 || regen.isPending}
          onClick={apply}
          className="mt-4"
        >
          Пересобрать с выбранной расстановкой
        </Button>
      )}
    </div>
  )
}
