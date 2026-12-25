"use client"

import { memo } from "react"

import {
  WET_ROOMS,
  along,
  centroid,
  dist,
  insetPolygon,
  roomInsets,
  wallChain,
  wallDir,
  wallNormal,
  type Fixed,
  type Model,
  type Opening,
  type Pt,
  type Wall,
} from "../geometry"
import { innerChains, visibleChains } from "../geometry/inner"
import { drawingTheme as T, fixedStyle } from "../theme"
import type { Selection } from "../model/store"

const fmtArea = (a: number | null) => (a == null ? "" : a.toFixed(2).replace(".", ","))
const pts = (p: Pt[]) => p.map((q) => `${q.x},${q.y}`).join(" ")

type Marks = Record<string, "error" | "warning">

function wallPolygon(w: Wall): Pt[] {
  const d = wallDir(w)
  const n = wallNormal(w)
  const h = w.thickness / 2
  // продлеваем на полтолщины, чтобы углы стыковались без щелей
  const a = { x: w.start.x - d.x * h, y: w.start.y - d.y * h }
  const b = { x: w.end.x + d.x * h, y: w.end.y + d.y * h }
  return [
    { x: a.x + n.x * h, y: a.y + n.y * h },
    { x: b.x + n.x * h, y: b.y + n.y * h },
    { x: b.x - n.x * h, y: b.y - n.y * h },
    { x: a.x - n.x * h, y: a.y - n.y * h },
  ]
}

/** Цепочка размеров: от точки a по направлению d, со сдвигом в сторону n от грани стены. */
function DimRows({ a, d, n, marks }: { a: Pt; d: Pt; n: Pt; marks: number[] }) {
  const rows = [{ off: T.dimGap, marks }]
  if (marks.length > 2) rows.push({ off: T.dimGap2, marks: [marks[0], marks[marks.length - 1]] })
  const angle = (Math.atan2(d.y, d.x) * 180) / Math.PI
  const textAngle = angle > 90 || angle <= -90 ? angle + 180 : angle
  const rad = (textAngle * Math.PI) / 180
  // подпись уходит от стены: вниз от линии, если помещение ниже базовой линии текста
  const below = -Math.sin(rad) * n.x + Math.cos(rad) * n.y > 0
  return (
    <g stroke={T.dimension} strokeWidth={T.dimStroke} fill={T.dimension}>
      {rows.map(({ off, marks }, ri) => {
        const P = (t: number) => ({ x: a.x + d.x * t + n.x * off, y: a.y + d.y * t + n.y * off })
        const from = P(marks[0])
        const to = P(marks[marks.length - 1])
        return (
          <g key={ri}>
            <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} />
            {marks.map((t) => {
              const p = P(t)
              const k = T.tick
              return (
                <line
                  key={t}
                  x1={p.x - (d.x + n.x) * k}
                  y1={p.y - (d.y + n.y) * k}
                  x2={p.x + (d.x + n.x) * k}
                  y2={p.y + (d.y + n.y) * k}
                />
              )
            })}
            {marks.slice(1).map((t, i) => {
              const len = Math.round(t - marks[i])
              if (len < 150) return null
              const mid = P((t + marks[i]) / 2)
              const tp = { x: mid.x + n.x * 70, y: mid.y + n.y * 70 }
              return (
                <text
                  key={t}
                  x={tp.x}
                  y={tp.y}
                  fontSize={T.dimFont}
                  textAnchor="middle"
                  dominantBaseline={below ? "hanging" : "auto"}
                  stroke="none"
                  transform={`rotate(${textAngle} ${tp.x} ${tp.y})`}
                >
                  {len}
                </text>
              )
            })}
          </g>
        )
      })}
    </g>
  )
}

/**
 * Размеры помещений по внутренним граням, те же числа, что на листе «Обмерный план». У стены, рядом
 * с которой помещений ещё нет, показываем длину по оси.
 */
function Dimensions({ m }: { m: Model }) {
  const chains = innerChains(m)
  const measured = new Set(chains.flatMap((c) => c.wallIds))
  return (
    <g data-testid="dimensions">
      {visibleChains(chains).map((c) => {
        const L = dist(c.a, c.b)
        const d = { x: (c.b.x - c.a.x) / L, y: (c.b.y - c.a.y) / L }
        return (
          <DimRows key={`${c.roomId}-${c.edges[0]}`} a={c.a} d={d} n={c.inward} marks={c.marks} />
        )
      })}
      {m.walls
        .filter((w) => !measured.has(w.id))
        .map((w) => {
          const n = wallNormal(w)
          const h = w.thickness / 2
          const a = { x: w.start.x + n.x * h, y: w.start.y + n.y * h }
          return <DimRows key={w.id} a={a} d={wallDir(w)} n={n} marks={wallChain(w, m.openings)} />
        })}
    </g>
  )
}

function OpeningShape({
  o,
  w,
  mark,
  selected,
}: {
  o: Opening
  w: Wall
  mark?: string
  selected: boolean
}) {
  const d = wallDir(w)
  const n = wallNormal(w)
  const h = w.thickness / 2
  const a = along(w, o.offset)
  const b = along(w, o.offset + o.width)
  const gap = [
    { x: a.x + n.x * (h + 2), y: a.y + n.y * (h + 2) },
    { x: b.x + n.x * (h + 2), y: b.y + n.y * (h + 2) },
    { x: b.x - n.x * (h + 2), y: b.y - n.y * (h + 2) },
    { x: a.x - n.x * (h + 2), y: a.y - n.y * (h + 2) },
  ]
  const stroke = selected
    ? T.select
    : mark === "error"
      ? T.error
      : mark === "warning"
        ? T.warning
        : T.opening
  const sw = selected ? 24 : T.thinStroke * 2
  const isWindow = o.type === "window" || o.type === "balcony_door"
  const label = isWindow
    ? o.type === "window"
      ? `h ок ${o.height} · h под ${o.sill_height}`
      : `h пр ${o.height}`
    : `h пр ${o.height}`
  const mid = along(w, o.offset + o.width / 2)
  const angle = (Math.atan2(d.y, d.x) * 180) / Math.PI
  const ta = angle > 90 || angle <= -90 ? angle + 180 : angle
  let leaf: React.ReactNode = null
  if (o.type === "door" || o.type === "balcony_door") {
    const inward = o.swing.endsWith("_in") ? 1 : -1
    const hingeAtStart = o.swing.startsWith("left")
    const hinge = hingeAtStart ? a : b
    const other = hingeAtStart ? b : a
    const r = o.width
    const tip = { x: hinge.x + n.x * inward * r, y: hinge.y + n.y * inward * r }
    const sweep = (hingeAtStart ? 1 : 0) ^ (inward > 0 ? 0 : 1)
    if (o.swing !== "sliding" && o.swing !== "none") {
      leaf = (
        <g fill="none" stroke={stroke} strokeWidth={sw}>
          <line x1={hinge.x} y1={hinge.y} x2={tip.x} y2={tip.y} />
          <path
            d={`M ${tip.x} ${tip.y} A ${r} ${r} 0 0 ${sweep} ${other.x} ${other.y}`}
            strokeDasharray="40 30"
          />
        </g>
      )
    }
  }
  return (
    <g data-kind="opening" data-id={o.id}>
      <polygon points={pts(gap)} fill={T.paper} stroke="none" />
      {isWindow ? (
        <g stroke={stroke} strokeWidth={sw}>
          {[-0.6, 0, 0.6].map((k) => (
            <line
              key={k}
              x1={a.x + n.x * h * k}
              y1={a.y + n.y * h * k}
              x2={b.x + n.x * h * k}
              y2={b.y + n.y * h * k}
            />
          ))}
          <line x1={gap[0].x} y1={gap[0].y} x2={gap[3].x} y2={gap[3].y} />
          <line x1={gap[1].x} y1={gap[1].y} x2={gap[2].x} y2={gap[2].y} />
        </g>
      ) : (
        <g stroke={stroke} strokeWidth={sw}>
          <line x1={gap[0].x} y1={gap[0].y} x2={gap[3].x} y2={gap[3].y} />
          <line x1={gap[1].x} y1={gap[1].y} x2={gap[2].x} y2={gap[2].y} />
        </g>
      )}
      {leaf}
      <text
        x={mid.x - n.x * (h + 150)}
        y={mid.y - n.y * (h + 150)}
        fontSize={T.smallFont}
        fill={T.muted}
        textAnchor="middle"
        dominantBaseline="middle"
        transform={`rotate(${ta} ${mid.x - n.x * (h + 150)} ${mid.y - n.y * (h + 150)})`}
      >
        {label}
      </text>
    </g>
  )
}

function FixedShape({ f, selected }: { f: Fixed; selected: boolean }) {
  const st = fixedStyle[f.type] ?? fixedStyle.column
  const { x, y } = f.position
  const { w, d } = f.size
  const stroke = selected ? T.select : st.stroke
  const sw = selected ? 24 : 10
  const common = { "data-kind": "fixed", "data-id": f.id }
  if (f.type === "riser_sewer" || f.type === "riser_water") {
    return (
      <circle {...common} cx={x} cy={y} r={w / 2} fill={st.fill} stroke={stroke} strokeWidth={sw} />
    )
  }
  return (
    <g {...common} transform={`rotate(${f.rotation} ${x} ${y})`}>
      <rect
        x={x - w / 2}
        y={y - d / 2}
        width={w}
        height={d}
        fill={st.fill}
        stroke={stroke}
        strokeWidth={sw}
      />
      {f.type === "vent_shaft" && (
        <polygon
          points={pts([
            { x: x - w / 2, y: y + d / 2 },
            { x: x + w / 2, y: y + d / 2 },
            { x: x + w / 2, y: y - d / 2 },
          ])}
          fill={st.stroke}
        />
      )}
      {(f.type === "radiator" || f.type === "convector") && (
        <line
          x1={x - w / 2}
          y1={y - d / 2}
          x2={x + w / 2}
          y2={y + d / 2}
          stroke={st.stroke}
          strokeWidth={6}
        />
      )}
      {st.label && (
        <text
          x={x}
          y={y}
          fontSize={Math.min(d * 0.8, 110)}
          textAnchor="middle"
          dominantBaseline="central"
          fill={st.stroke}
        >
          {st.label}
        </text>
      )}
    </g>
  )
}

export type PlanSvgProps = {
  model: Model
  selection?: Selection
  marks?: Marks
  showDimensions?: boolean
  showLabels?: boolean
}

/** Чертёж плана в координатах модели (мм). Рисуется внутри <svg viewBox>. */
export const PlanLayers = memo(function PlanLayers({
  model: m,
  selection = null,
  marks = {},
  showDimensions = true,
  showLabels = true,
}: PlanSvgProps) {
  const walls = new Map(m.walls.map((w) => [w.id, w]))
  const sel = (kind: string, id: string) => selection?.kind === kind && selection.id === id
  return (
    <g fontFamily="ui-sans-serif, system-ui, sans-serif">
      {m.rooms.map((r) => {
        const inner = insetPolygon(r.polygon, roomInsets(r, m.walls))
        const mark = marks[r.id]
        return (
          <polygon
            key={r.id}
            data-kind="room"
            data-id={r.id}
            points={pts(inner)}
            fill={
              sel("room", r.id)
                ? "#dbeafe"
                : WET_ROOMS.has(r.type) && r.type !== "kitchen_living" && r.type !== "kitchen"
                  ? T.roomWetFill
                  : T.roomFill
            }
            stroke={mark === "error" ? T.error : mark === "warning" ? T.warning : T.roomStroke}
            strokeWidth={mark ? 30 : 8}
          />
        )
      })}
      {m.walls.map((w) => {
        const bearing = w.kind === "exterior" || w.load_bearing === "yes"
        const mark = marks[w.id]
        const lowConf = w.confidence != null && w.confidence < 0.85
        return (
          <polygon
            key={w.id}
            data-kind="wall"
            data-id={w.id}
            points={pts(wallPolygon(w))}
            fill={bearing ? T.wallBearing : T.wallPartition}
            stroke={
              sel("wall", w.id)
                ? T.select
                : mark === "error"
                  ? T.error
                  : mark === "warning" || lowConf
                    ? T.warning
                    : "none"
            }
            strokeWidth={sel("wall", w.id) || mark || lowConf ? 30 : 0}
          />
        )
      })}
      {m.openings.map((o) => {
        const w = walls.get(o.wall_id)
        return w ? (
          <OpeningShape key={o.id} o={o} w={w} mark={marks[o.id]} selected={sel("opening", o.id)} />
        ) : null
      })}
      {m.fixed.map((f) => (
        <FixedShape key={f.id} f={f} selected={sel("fixed", f.id)} />
      ))}
      {showDimensions && <Dimensions m={m} />}
      {showLabels &&
        m.rooms.map((r) => {
          const c = centroid(insetPolygon(r.polygon, roomInsets(r, m.walls)))
          return (
            <g key={`l-${r.id}`} pointerEvents="none" textAnchor="middle" fill={T.label}>
              <text x={c.x} y={c.y - 120} fontSize={T.labelFont}>
                {r.name}
              </text>
              {r.number && (
                <g>
                  <rect
                    x={c.x - 150}
                    y={c.y - 30}
                    width={300}
                    height={190}
                    fill="none"
                    stroke={T.label}
                    strokeWidth={8}
                  />
                  <text x={c.x} y={c.y + 110} fontSize={T.dimFont}>
                    {r.number}
                  </text>
                </g>
              )}
              <text x={c.x} y={c.y + 330} fontSize={T.dimFont} fill={T.muted}>
                {fmtArea(r.area_m2)} м²
              </text>
            </g>
          )
        })}
    </g>
  )
})

/** Миниатюра плана (карточки шаблонов, итог). */
export function PlanPreview({ model, className }: { model: Model; className?: string }) {
  const xs = model.walls.flatMap((w) => [w.start.x, w.end.x])
  const ys = model.walls.flatMap((w) => [w.start.y, w.end.y])
  if (!xs.length) return <div className={className} />
  const pad = 600
  const x0 = Math.min(...xs) - pad
  const y0 = Math.min(...ys) - pad
  const vb = `${x0} ${y0} ${Math.max(...xs) - x0 + pad} ${Math.max(...ys) - y0 + pad}`
  return (
    <svg viewBox={vb} className={className} role="img" aria-label="План квартиры">
      <PlanLayers model={model} showDimensions={false} />
    </svg>
  )
}
