"use client"

import { useEffect, useState } from "react"
import { toast } from "sonner"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { errorMessage } from "@/lib/http"
import { track } from "@/features/projects/model/hooks"
import { cn } from "@/lib/utils"

import {
  FIXED_LABELS,
  WALL_KIND_LABELS,
  recompute,
  type FixedType,
  type WallKind,
} from "../geometry"
import { mergeDetected } from "../geometry/zones"
import { newEdit } from "../model/edit-events"
import { detectRooms } from "../model/hooks"
import { useScaleHint } from "../model/scale-hint"
import { useEditor, type Tool } from "../model/store"
import { EditorCanvas } from "./editor-canvas"
import { PropertiesPanel } from "./properties-panel"
import { ReviewBar } from "./review-bar"
import { ScaleNotice } from "./scale"

const TOOLS: { id: Tool; label: string; key: string; desktopOnly?: boolean }[] = [
  { id: "select", label: "Выбор", key: "V" },
  { id: "wall", label: "Стена", key: "W", desktopOnly: true },
  { id: "door", label: "Дверь", key: "D", desktopOnly: true },
  { id: "window", label: "Окно", key: "O", desktopOnly: true },
  { id: "fixed", label: "Стояки и щиты", key: "F", desktopOnly: true },
  { id: "zone", label: "Зоны", key: "R", desktopOnly: true },
]

export function PlanEditor({
  projectId,
  underlayUrl,
  readOnly,
  footer,
  notes,
  operator = false,
  showZoom,
  scaleGuessed = false,
}: {
  projectId: string
  operator?: boolean
  showZoom?: boolean
  underlayUrl?: string | null
  readOnly?: boolean
  footer?: React.ReactNode
  /** Общие замечания распознавания: рядом с планом, а не над ним. */
  notes?: React.ReactNode
  /** Распознавание не нашло масштаб (scale_guess): предложить задать его по стене. */
  scaleGuessed?: boolean
}) {
  const tool = useEditor((s) => s.tool)
  const issues = useEditor((s) => s.issues)
  const dirty = useEditor((s) => s.dirty)
  const conflict = useEditor((s) => s.conflict)
  const past = useEditor((s) => s.past.length)
  const future = useEditor((s) => s.future.length)
  const wallKind = useEditor((s) => s.wallKind)
  const fixedType = useEditor((s) => s.fixedType)
  const [focus, setFocus] = useState<{ id: string; at: number } | null>(null)
  const [findingRooms, setFindingRooms] = useState(false)
  const st = useEditor.getState()
  const status = useEditor((s) => s.status)
  const scale = useScaleHint(projectId, scaleGuessed)

  useEffect(() => {
    if (operator) return
    return useEditor.subscribe((s, prev) => {
      const type = newEdit(s, prev)
      if (type) track("plan_edit_action", { type }, projectId)
    })
  }, [operator, projectId])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (
        t.tagName === "INPUT" ||
        t.closest('[role="combobox"], [role="listbox"], [role="option"]') ||
        t.tagName === "TEXTAREA" ||
        readOnly
      )
        return
      const s = useEditor.getState()
      const mod = e.ctrlKey || e.metaKey
      // по месту клавиши: в русской раскладке W это «ц», Z это «я»
      if (mod && e.code === "KeyZ") {
        e.preventDefault()
        if (e.shiftKey) s.redo()
        else s.undo()
        return
      }
      if (e.key === "Escape") return s.drawFrom ? s.setDrawFrom(null) : s.setTool("select")
      if ((e.key === "Delete" || e.key === "Backspace") && s.selection && s.model) {
        const sel = s.selection
        const m = s.model
        if (sel.kind === "wall")
          s.apply(
            recompute({
              ...m,
              walls: m.walls.filter((w) => w.id !== sel.id),
              openings: m.openings.filter((o) => o.wall_id !== sel.id),
            }),
          )
        else {
          const key = sel.kind === "opening" ? "openings" : sel.kind === "room" ? "rooms" : "fixed"
          s.apply({ ...m, [key]: (m[key] as { id: string }[]).filter((x) => x.id !== sel.id) })
        }
        s.select(null)
        return
      }
      const hit = TOOLS.find((x) => e.code === `Key${x.key}`)
      if (hit && !mod) s.setTool(hit.id)
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [readOnly])

  const findRooms = async () => {
    let m = useEditor.getState().model
    if (!m) return
    setFindingRooms(true)
    try {
      let polys = await detectRooms(projectId, m, operator)
      // пока сервер искал, план могли поправить: ищем по новому, правку не теряем
      for (let latest = useEditor.getState().model; latest && latest !== m;) {
        m = latest
        polys = await detectRooms(projectId, m, operator)
        latest = useEditor.getState().model
      }
      if (!polys.length) return toast("Замкнутых контуров не нашли: проверьте, что стены соединены")
      const found = mergeDetected(m, polys)
      const next = recompute({ ...m, rooms: found.rooms })
      st.apply(next)
      if (found.keptZones) {
        const joined = recompute({
          ...m,
          rooms: mergeDetected(m, polys, { keepZones: false }).rooms,
        })
        toast.success(
          `Помещений: ${found.rooms.length}. Зоны без стен между ними оставили: ${found.keptZones}`,
          {
            duration: 10_000,
            action: {
              label: "Объединить",
              onClick: () => {
                if (useEditor.getState().model === next) st.apply(joined)
                else toast("План уже изменился. Нажмите «Найти помещения» ещё раз")
              },
            },
          },
        )
      } else if (found.lostZones) {
        toast.warning(
          `Помещений: ${found.rooms.length}. Стены изменились, поэтому часть зон объединили. Проверьте план`,
        )
      } else toast.success(`Помещений: ${found.rooms.length}. Укажите тип у новых`)
    } catch (e) {
      toast.error(errorMessage(e))
    } finally {
      setFindingRooms(false)
    }
  }

  /** Стену соединили, и одно помещение стало двумя: прихожая больше не часть спальни. */
  const splitRooms = async () => {
    const m = useEditor.getState().model
    if (!m) return
    try {
      const found = mergeDetected(m, await detectRooms(projectId, m, operator))
      // пока сервер искал, план поправили ещё раз: пересчитает следующая правка
      if (useEditor.getState().model !== m || found.rooms.length <= m.rooms.length) return
      st.apply(recompute({ ...m, rooms: found.rooms }))
      toast.success(`Помещений стало больше: ${found.rooms.length}. Укажите тип у новых`)
    } catch {
      // исправление стены уже сохранено, помещения можно найти кнопкой на панели
    }
  }

  const show = (id: string) => {
    const m = useEditor.getState().model
    const kind = m?.walls.some((w) => w.id === id)
      ? "wall"
      : m?.openings.some((o) => o.id === id)
        ? "opening"
        : m?.rooms.some((r) => r.id === id)
          ? "room"
          : "fixed"
    st.select({ kind, id })
    setFocus({ id, at: Date.now() })
  }

  const errors = issues.filter((i) => i.level === "error")
  const warnings = issues.filter((i) => i.level === "warning")

  return (
    <div className="flex flex-col gap-3">
      {conflict && (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-3">
            План изменился в другом окне или его поправил инженер.
            <Button size="sm" variant="outline" onClick={() => window.location.reload()}>
              Загрузить свежую версию
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Инструменты">
          <div data-slot="editor-tools" className="flex items-center gap-1">
            {TOOLS.map((t) => (
              <Button
                key={t.id}
                size="sm"
                aria-pressed={tool === t.id}
                variant={tool === t.id ? "default" : "outline"}
                className={cn(t.desktopOnly && "hidden md:inline-flex")}
                onClick={() => st.setTool(t.id)}
                title={`${t.label} (${t.key})`}
              >
                {t.label}
              </Button>
            ))}
            {tool === "wall" && (
              <Select
                aria-label="Тип новой стены"
                className="hidden w-40 md:flex"
                value={wallKind}
                onValueChange={(next) => st.set({ wallKind: next as WallKind })}
                items={Object.entries(WALL_KIND_LABELS).map(([value, label]) => ({ value, label }))}
              />
            )}
            {tool === "fixed" && (
              <Select
                aria-label="Что поставить"
                className="hidden w-60 md:flex"
                value={fixedType}
                onValueChange={(next) => st.set({ fixedType: next as FixedType })}
                items={Object.entries(FIXED_LABELS).map(([value, label]) => ({ value, label }))}
              />
            )}
          </div>
          <div data-slot="editor-actions" className="ml-auto flex items-center gap-1">
            <Button
              size="sm"
              variant="ghost"
              disabled={!past}
              onClick={() => st.undo()}
              title="Отменить (Ctrl+Z)"
            >
              Отменить
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={!future}
              onClick={() => st.redo()}
              title="Повторить (Ctrl+Shift+Z)"
            >
              Повторить
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="hidden md:inline-flex"
              disabled={findingRooms}
              onClick={findRooms}
            >
              {findingRooms ? "Ищем…" : "Найти помещения"}
            </Button>
          </div>
          <span className="text-xs text-muted-foreground" aria-live="polite">
            {dirty ? "Есть несохранённые изменения" : "Сохранено"}
          </span>
        </div>
      )}
      <div data-slot="editor-workspace" className="grid gap-3 lg:grid-cols-[1fr_280px]">
        <div
          data-slot="editor-paper"
          className="relative h-[60vh] min-h-[360px] overflow-hidden rounded-lg border"
        >
          <EditorCanvas
            showZoom={showZoom}
            underlayUrl={underlayUrl}
            readOnly={readOnly}
            focus={focus}
          />
        </div>
        <aside className="space-y-4">
          {!readOnly && status !== "confirmed" && (
            <ReviewBar onShow={show} onWallFixed={() => void splitRooms()} />
          )}
          {scale.pending && !readOnly && status !== "confirmed" && (
            <ScaleNotice onConfirm={scale.confirm} />
          )}
          {notes}
          <PropertiesPanel readOnly={readOnly} onScaleConfirmed={scale.confirm} />
          {(errors.length > 0 || warnings.length > 0) && (
            <div className="space-y-2">
              <h3 className="text-sm font-medium">Проверьте эти места</h3>
              <ul className="space-y-1 text-sm" data-testid="issues">
                {[...errors, ...warnings].map((i, k) => (
                  <li key={k}>
                    <button
                      type="button"
                      className={cn(
                        "text-left hover:underline",
                        i.level === "error" ? "text-destructive" : "text-amber-700",
                      )}
                      onClick={() => i.element_id && show(i.element_id)}
                    >
                      {i.level === "error" ? "Ошибка: " : "Проверьте: "}
                      {i.message}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="text-xs text-muted-foreground md:hidden">
            На телефоне можно поправить размеры и типы помещений. Рисовать стены удобнее на
            компьютере.
          </p>
          {footer}
        </aside>
      </div>
    </div>
  )
}
