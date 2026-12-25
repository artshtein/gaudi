"use client"

import { Maximize, Minus, Plus } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import {
  bounds,
  dist,
  fixedDefaults,
  moveNode,
  nextId,
  projectOnWall,
  recompute,
  snapGrid,
  snapPoint,
  wallLength,
  type Model,
  type Pt,
} from "../geometry"
import { useEditor } from "../model/store"
import { drawingTheme as T } from "../theme"
import { PlanLayers } from "./plan-svg"

type VB = { x: number; y: number; w: number; h: number }
type Drag =
  | { type: "pan"; start: Pt; vb: VB }
  | { type: "node"; from: Pt; before: Model; moved: boolean }
  | { type: "fixed"; id: string; offset: Pt; before: Model; moved: boolean }
  | { type: "opening"; id: string; grab: number; before: Model; moved: boolean }
  | null

export function fitView(m: Model, aspect: number): VB {
  const b = bounds(m)
  const pad = 1200
  let w = b.w + pad * 2
  let h = b.h + pad * 2
  if (w / h > aspect) h = w / aspect
  else w = h * aspect
  return { x: b.x + b.w / 2 - w / 2, y: b.y + b.h / 2 - h / 2, w, h }
}

export function EditorCanvas({
  underlayUrl,
  readOnly = false,
  focus,
  recognitionMarks = [],
  showZoom,
}: {
  underlayUrl?: string | null
  readOnly?: boolean
  focus?: { id: string; at: number } | null
  recognitionMarks?: string[]
  showZoom?: boolean
}) {
  const svgRef = useRef<SVGSVGElement>(null)
  const model = useEditor((s) => s.model)
  const selection = useEditor((s) => s.selection)
  const tool = useEditor((s) => s.tool)
  const drawFrom = useEditor((s) => s.drawFrom)
  const issues = useEditor((s) => s.issues)
  const [vb, setVb] = useState<VB | null>(null)
  const [hover, setHover] = useState<Pt | null>(null)
  const drag = useRef<Drag>(null)

  const aspect = () => {
    const el = svgRef.current
    return el && el.clientHeight ? el.clientWidth / el.clientHeight : 1.5
  }

  useEffect(() => {
    if (model && !vb) setVb(fitView(model, aspect()))
  }, [model, vb])

  // переход к элементу из списка «проверьте эти места»
  useEffect(() => {
    if (!focus || !model || !vb) return
    const m = model
    const p =
      m.walls.find((w) => w.id === focus.id)?.start ??
      m.fixed.find((f) => f.id === focus.id)?.position ??
      m.rooms.find((r) => r.id === focus.id)?.polygon[0] ??
      (() => {
        const o = m.openings.find((x) => x.id === focus.id)
        return o ? m.walls.find((w) => w.id === o.wall_id)?.start : undefined
      })()
    if (p) setVb((v) => (v ? { ...v, x: p.x - v.w / 2, y: p.y - v.h / 2 } : v))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.at])

  const toWorld = useCallback((e: { clientX: number; clientY: number }): Pt => {
    const svg = svgRef.current!
    const pt = svg.createSVGPoint()
    pt.x = e.clientX
    pt.y = e.clientY
    const r = pt.matrixTransform(svg.getScreenCTM()!.inverse())
    return { x: r.x, y: r.y }
  }, [])

  const mmPerPx = () => (vb && svgRef.current ? vb.w / svgRef.current.clientWidth : 10)

  const zoom = (k: number, anchor?: Pt) => {
    if (!vb) return
    const p = anchor ?? { x: vb.x + vb.w / 2, y: vb.y + vb.h / 2 }
    const w = Math.min(Math.max(vb.w * k, 1500), 60000)
    const kk = w / vb.w
    setVb({ x: p.x - (p.x - vb.x) * kk, y: p.y - (p.y - vb.y) * kk, w, h: vb.h * kk })
  }

  const { apply, preview, commitDrag, select, setDrawFrom } = useEditor.getState()

  const onPointerDown = (e: React.PointerEvent) => {
    if (!model || !vb || e.button === 2) return
    ;(e.target as Element).setPointerCapture?.(e.pointerId)
    const p = toWorld(e)
    const el = (e.target as Element).closest("[data-kind]")
    const kind = el?.getAttribute("data-kind")
    const id = el?.getAttribute("data-id") ?? ""

    if (readOnly || tool === "select") {
      if (!readOnly && kind === "node") {
        const [x, y] = id.split(",").map(Number)
        drag.current = { type: "node", from: { x, y }, before: model, moved: false }
        return
      }
      if (!readOnly && kind === "fixed") {
        const f = model.fixed.find((x) => x.id === id)!
        select({ kind: "fixed", id })
        drag.current = {
          type: "fixed",
          id,
          offset: { x: f.position.x - p.x, y: f.position.y - p.y },
          before: model,
          moved: false,
        }
        return
      }
      if (!readOnly && kind === "opening") {
        const o = model.openings.find((x) => x.id === id)!
        const w = model.walls.find((x) => x.id === o.wall_id)!
        select({ kind: "opening", id })
        drag.current = {
          type: "opening",
          id,
          grab: projectOnWall(w, p) - o.offset,
          before: model,
          moved: false,
        }
        return
      }
      if (kind === "wall" || kind === "room") select({ kind, id })
      else if (kind !== "opening" && kind !== "fixed") select(null)
      drag.current = { type: "pan", start: { x: e.clientX, y: e.clientY }, vb }
      return
    }

    if (tool === "wall") {
      const q = snapPoint(model, p, 12 * mmPerPx(), drawFrom ?? undefined)
      if (!drawFrom) return setDrawFrom(q)
      if (dist(drawFrom, q) < 100) return
      const kindW = useEditor.getState().wallKind
      const wall = {
        id: nextId("w", model.walls),
        start: drawFrom,
        end: q,
        thickness: kindW === "exterior" ? 300 : kindW === "interior" ? 200 : 100,
        height: null,
        kind: kindW,
        load_bearing: kindW === "partition" ? ("no" as const) : ("unknown" as const),
        material: "unknown" as const,
        confidence: null,
      }
      apply(recompute({ ...model, walls: [...model.walls, wall] }))
      setDrawFrom(q)
      return
    }

    if (tool === "door" || tool === "window") {
      if (kind !== "wall") return toast("Кликните по стене")
      const w = model.walls.find((x) => x.id === id)!
      if (tool === "window" && w.kind !== "exterior")
        return toast.error("Окно ставится только на наружную стену")
      const width = tool === "window" ? 1500 : 800
      const L = wallLength(w)
      if (L < width + 100) return toast.error("Стена слишком короткая для проёма")
      const offset = Math.round(
        Math.max(50, Math.min(L - width - 50, projectOnWall(w, p) - width / 2)),
      )
      const o = {
        id: nextId(tool === "window" ? "o" : "d", model.openings),
        type: tool,
        wall_id: w.id,
        offset,
        width,
        height: tool === "window" ? 1500 : 2100,
        sill_height: tool === "window" ? 850 : 0,
        swing: tool === "window" ? ("none" as const) : ("left_in" as const),
        radiator_below: tool === "window",
        confidence: null,
      }
      apply({ ...model, openings: [...model.openings, o] })
      select({ kind: "opening", id: o.id })
      return
    }

    if (tool === "fixed") {
      const type = useEditor.getState().fixedType
      const f = {
        id: nextId("f", model.fixed),
        type,
        position: { x: snapGrid(p.x), y: snapGrid(p.y) },
        size: fixedDefaults(type),
        rotation: 0,
        wall_id: null,
        room_id: null,
      }
      apply({ ...model, fixed: [...model.fixed, f] })
      select({ kind: "fixed", id: f.id })
    }
  }

  const onPointerMove = (e: React.PointerEvent) => {
    if (!model) return
    const p = toWorld(e)
    if (tool === "wall") setHover(snapPoint(model, p, 12 * mmPerPx(), drawFrom ?? undefined))
    const d = drag.current
    if (!d) return
    if (d.type === "pan") {
      const k = d.vb.w / svgRef.current!.clientWidth
      setVb({
        ...d.vb,
        x: d.vb.x - (e.clientX - d.start.x) * k,
        y: d.vb.y - (e.clientY - d.start.y) * k,
      })
    } else if (d.type === "node") {
      const q = snapPoint(d.before, p, 0)
      preview(moveNode(d.before, d.from, q))
      d.moved = true
    } else if (d.type === "fixed") {
      const pos = { x: snapGrid(p.x + d.offset.x), y: snapGrid(p.y + d.offset.y) }
      preview({
        ...d.before,
        fixed: d.before.fixed.map((f) => (f.id === d.id ? { ...f, position: pos } : f)),
      })
      d.moved = true
    } else if (d.type === "opening") {
      const o = d.before.openings.find((x) => x.id === d.id)!
      const w = d.before.walls.find((x) => x.id === o.wall_id)!
      const L = wallLength(w)
      const off = snapGrid(Math.max(50, Math.min(L - o.width - 50, projectOnWall(w, p) - d.grab)))
      preview({
        ...d.before,
        openings: d.before.openings.map((x) => (x.id === d.id ? { ...x, offset: off } : x)),
      })
      d.moved = true
    }
  }

  const onPointerUp = () => {
    const d = drag.current
    drag.current = null
    if (d && d.type !== "pan" && d.moved) commitDrag(d.before)
  }

  if (!model) return null
  const view = vb ?? fitView(model, 1.5)
  const marks: Record<string, "error" | "warning"> = {}
  for (const id of recognitionMarks) marks[id] = "warning"
  for (const i of issues)
    if (i.element_id && marks[i.element_id] !== "error") marks[i.element_id] = i.level
  const selWall = selection?.kind === "wall" ? model.walls.find((w) => w.id === selection.id) : null
  const handleR = 7 * (view.w / (svgRef.current?.clientWidth || 1000))
  const u = model.meta.underlay

  const drawing = (
    <svg
      ref={svgRef}
      viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
      className="h-full w-full touch-none select-none bg-white"
      style={{ cursor: tool === "select" ? "default" : "crosshair" }}
      onWheel={(e) => zoom(Math.exp(e.deltaY * 0.0015), toWorld(e))}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerLeave={() => setHover(null)}
      onContextMenu={(e) => {
        e.preventDefault()
        setDrawFrom(null)
      }}
      role="application"
      aria-label="Редактор плана квартиры"
    >
      {u && underlayUrl && (
        <image
          href={underlayUrl}
          x={u.offset.x}
          y={u.offset.y}
          width={u.width_mm}
          height={u.width_mm}
          preserveAspectRatio="xMinYMin meet"
          opacity={u.opacity}
          pointerEvents="none"
        />
      )}
      <PlanLayers model={model} selection={selection} marks={marks} />
      {selWall &&
        !readOnly &&
        tool === "select" &&
        [selWall.start, selWall.end].map((n) => (
          <circle
            key={`${n.x},${n.y}`}
            data-kind="node"
            data-id={`${n.x},${n.y}`}
            cx={n.x}
            cy={n.y}
            r={handleR}
            fill="#fff"
            stroke={T.select}
            strokeWidth={handleR / 3}
            style={{ cursor: "move" }}
          />
        ))}
      {tool === "wall" && hover && (
        <g pointerEvents="none">
          <circle cx={hover.x} cy={hover.y} r={handleR * 0.8} fill={T.select} />
          {drawFrom && (
            <>
              <line
                x1={drawFrom.x}
                y1={drawFrom.y}
                x2={hover.x}
                y2={hover.y}
                stroke={T.select}
                strokeWidth={handleR / 2}
                strokeDasharray={`${handleR * 2} ${handleR}`}
              />
              <text
                x={(drawFrom.x + hover.x) / 2}
                y={(drawFrom.y + hover.y) / 2 - 150}
                fontSize={T.labelFont}
                fill={T.select}
                textAnchor="middle"
              >
                {Math.round(dist(drawFrom, hover))} мм
              </text>
            </>
          )}
        </g>
      )}
    </svg>
  )

  if (!showZoom) return drawing
  return (
    <>
      {drawing}
      {!underlayUrl && !model.walls.length && !model.fixed.length && tool === "select" && (
        <p data-slot="editor-empty">
          <span className="hidden md:inline">
            Выберите «Стена» и отметьте на плане начало и конец первой стены.
          </span>
          <span className="md:hidden">Откройте проект на компьютере, чтобы начертить стены.</span>
        </p>
      )}
      <div role="group" aria-label="Масштаб плана" data-slot="editor-zoom">
        <button type="button" aria-label="Уменьшить" onClick={() => zoom(1.4)}>
          <Minus />
        </button>
        <button type="button" aria-label="Увеличить" onClick={() => zoom(1 / 1.4)}>
          <Plus />
        </button>
        <button
          type="button"
          aria-label="Показать весь план"
          onClick={() => setVb(fitView(model, aspect()))}
        >
          <Maximize />
        </button>
      </div>
    </>
  )
}
