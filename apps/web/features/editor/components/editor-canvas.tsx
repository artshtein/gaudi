"use client"

import { Maximize, Minus, Plus } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import {
  addWall,
  along,
  bounds,
  centroid,
  cursorAngle,
  dist,
  fixedDefaults,
  moveNode,
  nextId,
  pointInPolygon,
  polarPoint,
  projectOnWall,
  snapGrid,
  snapPoint,
  wallLength,
  type Model,
  type Pt,
  type Room,
} from "../geometry"
import { unsure } from "../geometry/fixes"
import { middle, pinchView, zoomView, type View } from "../geometry/view"
import { splitRoom } from "../geometry/zones"
import { useEditor } from "../model/store"
import { drawingTheme as T } from "../theme"
import { DrawHint, EMPTY, WallEntry, parseTyped, type Typed } from "./draw-panel"
import { PlanLayers } from "./plan-svg"

type Drag =
  | { type: "pan"; start: Pt; vb: View }
  | { type: "pinch"; ids: [number, number]; from: [Pt, Pt]; anchor: Pt; vb: View }
  | { type: "node"; from: Pt; before: Model; moved: boolean }
  | { type: "fixed"; id: string; offset: Pt; before: Model; moved: boolean }
  | { type: "opening"; id: string; grab: number; before: Model; moved: boolean }
  | null

export function fitView(m: Model, aspect: number): View {
  const b = bounds(m)
  const pad = 1200
  let w = b.w + pad * 2
  let h = b.h + pad * 2
  if (w / h > aspect) h = w / aspect
  else w = h * aspect
  return { x: b.x + b.w / 2 - w / 2, y: b.y + b.h / 2 - h / 2, w, h }
}

const FOCUS_MM = 7000
const roomCenter = (r?: Room) => r && centroid(r.polygon)

export function EditorCanvas({
  underlayUrl,
  readOnly = false,
  focus,
  showZoom,
}: {
  underlayUrl?: string | null
  readOnly?: boolean
  focus?: { id: string; at: number } | null
  showZoom?: boolean
}) {
  const svgRef = useRef<SVGSVGElement>(null)
  const model = useEditor((s) => s.model)
  const selection = useEditor((s) => s.selection)
  const tool = useEditor((s) => s.tool)
  const drawFrom = useEditor((s) => s.drawFrom)
  const issues = useEditor((s) => s.issues)
  const [vb, setVb] = useState<View | null>(null)
  const [hover, setHover] = useState<Pt | null>(null)
  const drag = useRef<Drag>(null)
  const fingers = useRef(new Map<number, Pt>())
  // что было до касания первым пальцем: если за ним пришёл второй, это жест, а не правка
  const beforeTouch = useRef<Pick<
    ReturnType<typeof useEditor.getState>,
    "past" | "drawFrom" | "selection"
  > | null>(null)
  // длина и угол с клавиатуры; aimAngle: куда последний раз вёл курсор, после Enter не меняется,
  // чтобы следующая стена продолжала направление
  const [typed, setTyped] = useState<Typed>(EMPTY)
  const [aimAngle, setAimAngle] = useState(0)
  useEffect(() => setTyped(EMPTY), [drawFrom])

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
    const wall = m.walls.find((w) => w.id === focus.id)
    const p =
      (wall && along(wall, wallLength(wall) / 2)) ??
      m.fixed.find((f) => f.id === focus.id)?.position ??
      roomCenter(m.rooms.find((r) => r.id === focus.id)) ??
      (() => {
        const o = m.openings.find((x) => x.id === focus.id)
        const host = o && m.walls.find((w) => w.id === o.wall_id)
        return o && host ? along(host, o.offset + o.width / 2) : undefined
      })()
    if (!p) return
    // издалека место не разглядеть: приближаем, но уже выбранный клиентом масштаб не отдаляем
    setVb((v) => {
      if (!v) return v
      const k = Math.min(1, FOCUS_MM / v.w)
      const [w, h] = [v.w * k, v.h * k]
      return { x: p.x - w / 2, y: p.y - h / 2, w, h }
    })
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
    setVb(zoomView(vb, k, anchor ?? { x: vb.x + vb.w / 2, y: vb.y + vb.h / 2 }))
  }

  // React вешает wheel пассивно, и страница прокручивалась вместе с масштабом плана
  const onWheel = useRef<(e: WheelEvent) => void>(() => {})
  useEffect(() => {
    onWheel.current = (e) => {
      e.preventDefault()
      zoom(Math.exp(e.deltaY * 0.0015), toWorld(e))
    }
  })
  const ready = Boolean(model)
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    const f = (e: WheelEvent) => onWheel.current(e)
    svg.addEventListener("wheel", f, { passive: false })
    return () => svg.removeEventListener("wheel", f)
  }, [ready])

  const { apply, preview, commitDrag, select, setDrawFrom, setTool } = useEditor.getState()

  const snap = (m: Model, p: Pt) => snapPoint(m, p, 12 * mmPerPx(), drawFrom ?? undefined)
  const input = parseTyped(typed)
  /** Конец стены: набранная длина и угол сильнее курсора, пустой угол берётся по курсору. */
  const wallEnd = (cursor: Pt | null): Pt | null => {
    if (!drawFrom || input.length === null) return cursor
    if (Number.isNaN(input.length) || Number.isNaN(input.angle)) return null
    return polarPoint(drawFrom, input.length, input.angle ?? aimAngle)
  }
  const placeWall = (end: Pt | null) => {
    if (!model || !drawFrom || !end) return
    const next = addWall(model, drawFrom, end, useEditor.getState().wallKind)
    if (!next) return
    apply(next)
    setDrawFrom(next.walls[next.walls.length - 1].end)
  }
  const splitAt = (end: Pt) => {
    if (!model || !drawFrom || selection?.kind !== "room") return
    const r = splitRoom(model, selection.id, drawFrom, end)
    if (!r.ok) {
      setDrawFrom(null)
      toast.error(
        r.reason === "small"
          ? "Зона получается меньше 1 м². Проведите линию дальше от стены"
          : "Линия не прошла через помещение. Проведите её внутри, от стены к стене",
      )
      return
    }
    apply(r.model)
    setTool("select")
    select({ kind: "room", id: r.newId })
    toast.success("Помещение разделили. Укажите тип новой зоны")
  }

  /** Второй палец: отменяет то, что успел сделать первый, и начинает жест. */
  const startPinch = () => {
    const d = drag.current
    if (d && d.type !== "pan" && d.type !== "pinch" && d.moved) preview(d.before)
    const was = beforeTouch.current
    if (was) {
      if (useEditor.getState().past !== was.past) useEditor.getState().undo()
      setDrawFrom(was.drawFrom)
      select(was.selection)
    }
    setHover(null)
    const [[i, a], [j, b]] = [...fingers.current]
    const m = middle([a, b])
    drag.current = {
      type: "pinch",
      ids: [i, j],
      from: [a, b],
      anchor: toWorld({ clientX: m.x, clientY: m.y }),
      vb: vb!,
    }
  }

  const onPointerDown = (e: React.PointerEvent) => {
    if (!model || !vb || e.button === 2) return
    ;(e.target as Element).setPointerCapture?.(e.pointerId)
    if (e.pointerType === "touch") {
      fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
      if (fingers.current.size === 2) return startPinch()
      if (fingers.current.size > 2) return
      const { past, drawFrom, selection } = useEditor.getState()
      beforeTouch.current = { past, drawFrom, selection }
    }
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
      const q = snap(model, p)
      if (drawFrom) placeWall(wallEnd(q))
      else setDrawFrom(q)
      return
    }

    if (tool === "zone") {
      if (drawFrom) return splitAt(snap(model, p))
      const under = model.rooms.find((r) => pointInPolygon(p, r.polygon))
      if (selection?.kind === "room" && (!under || under.id === selection.id))
        return setDrawFrom(snap(model, p))
      if (under) select({ kind: "room", id: under.id })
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
    if (fingers.current.has(e.pointerId))
      fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    const g = drag.current
    if (g?.type === "pinch") {
      const [a, b] = g.ids.map((id) => fingers.current.get(id))
      if (a && b) setVb(pinchView(g.vb, g.from, [a, b], g.anchor, svgRef.current!.clientWidth))
      return
    }
    // после жеста один палец ещё на экране: он уже ничего не рисует и не двигает
    if (e.pointerType === "touch" && !g && tool === "select") return
    const p = toWorld(e)
    if (tool === "wall" || tool === "zone") {
      const q = snap(model, p)
      setHover(q)
      if (drawFrom && dist(drawFrom, q) > 0) setAimAngle(cursorAngle(drawFrom, q))
    }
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

  const onPointerUp = (e: React.PointerEvent) => {
    fingers.current.delete(e.pointerId)
    const d = drag.current
    drag.current = null
    if (d && d.type !== "pan" && d.type !== "pinch" && d.moved) commitDrag(d.before)
  }

  if (!model) return null
  const view = vb ?? fitView(model, 1.5)
  const marks: Record<string, "error" | "warning"> = {}
  if (model) for (const o of unsure(model)) marks[o.id] = "warning"
  for (const i of issues)
    if (i.element_id && marks[i.element_id] !== "error") marks[i.element_id] = i.level
  const selWall = selection?.kind === "wall" ? model.walls.find((w) => w.id === selection.id) : null
  const handleR = 7 * (view.w / (svgRef.current?.clientWidth || 1000))
  // подписи предпросмотра читаются при любом приближении
  const previewFont = Math.max(T.labelFont, handleR * 2)
  const u = model.meta.underlay
  const zoneRoom = tool === "zone" && selection?.kind === "room" ? selection.id : null
  const end = tool === "wall" ? wallEnd(hover) : hover
  const split = zoneRoom && drawFrom && hover ? splitRoom(model, zoneRoom, drawFrom, hover) : null
  const zones = split?.ok
    ? split.model.rooms.filter((r) => r.id === zoneRoom || r.id === split.newId)
    : []

  const drawing = (
    <svg
      ref={svgRef}
      viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
      className="h-full w-full touch-none select-none bg-white"
      style={{ cursor: tool === "select" ? "default" : "crosshair" }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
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
      {((tool === "wall" && end) || (zoneRoom && hover)) && end && (
        <g pointerEvents="none" data-testid="draw-preview">
          <circle cx={end.x} cy={end.y} r={handleR * 0.8} fill={T.select} />
          {split?.ok ? (
            <>
              <line
                x1={split.cut[0].x}
                y1={split.cut[0].y}
                x2={split.cut[1].x}
                y2={split.cut[1].y}
                stroke={T.select}
                strokeWidth={handleR / 2}
                strokeDasharray={`${handleR * 2} ${handleR}`}
              />
              {zones.map((r) => {
                const c = centroid(r.polygon)
                return (
                  <text
                    key={r.id}
                    x={c.x}
                    y={c.y}
                    dominantBaseline="middle"
                    stroke={T.paper}
                    strokeWidth={previewFont / 4}
                    paintOrder="stroke"
                    fontSize={previewFont}
                    fill={T.select}
                    textAnchor="middle"
                  >
                    {r.area_m2?.toFixed(2).replace(".", ",")} м²
                  </text>
                )
              })}
            </>
          ) : drawFrom ? (
            <>
              <line
                x1={drawFrom.x}
                y1={drawFrom.y}
                x2={end.x}
                y2={end.y}
                stroke={tool === "zone" ? T.error : T.select}
                strokeWidth={handleR / 2}
                strokeDasharray={`${handleR * 2} ${handleR}`}
              />
              <text
                x={(drawFrom.x + end.x) / 2}
                y={(drawFrom.y + end.y) / 2 - previewFont}
                fontSize={previewFont}
                fill={T.select}
                textAnchor="middle"
              >
                {Math.round(dist(drawFrom, end))} мм
              </text>
            </>
          ) : null}
        </g>
      )}
    </svg>
  )

  const panel =
    readOnly || (tool !== "wall" && tool !== "zone") ? null : tool === "wall" && drawFrom ? (
      <WallEntry
        typed={typed}
        aimAngle={aimAngle}
        onChange={setTyped}
        onSubmit={() => input.length !== null && placeWall(wallEnd(null))}
        onCancel={() => setDrawFrom(null)}
      />
    ) : (
      <DrawHint>
        {tool === "wall"
          ? "Отметьте начало стены. Дальше можно кликать или набрать длину цифрами."
          : !zoneRoom
            ? "Выберите помещение, которое хотите разделить."
            : drawFrom
              ? "Отметьте вторую точку. Линия сама дойдёт до стен."
              : "Отметьте первую точку границы между зонами."}
      </DrawHint>
    )

  if (!showZoom)
    return (
      <>
        {drawing}
        {panel}
      </>
    )
  return (
    <>
      {drawing}
      {panel}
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
