"use client"

import { create } from "zustand"

import type { Issue, Model, Pt } from "../geometry"

export type Tool = "select" | "wall" | "door" | "window" | "fixed" | "zone"
export type Selection =
  | { kind: "wall"; id: string }
  | { kind: "opening"; id: string }
  | { kind: "room"; id: string }
  | { kind: "fixed"; id: string }
  | null

const HISTORY = 100

type State = {
  model: Model | null
  version: number
  status: "draft" | "confirmed"
  past: Model[]
  future: Model[]
  dirty: boolean
  tool: Tool
  fixedType: Model["fixed"][number]["type"]
  wallKind: Model["walls"][number]["kind"]
  selection: Selection
  drawFrom: Pt | null
  issues: Issue[]
  conflict: boolean
  /** При каком масштабе размеры были угаданы, см. model/scale-hint.ts */
  scaleGuess: string | null
  load: (model: Model, version: number, status: "draft" | "confirmed") => void
  /** Изменение модели с записью в историю (undo). */
  apply: (next: Model) => void
  /** Изменение без записи (во время перетаскивания); потом commitDrag. */
  preview: (next: Model) => void
  commitDrag: (before: Model) => void
  undo: () => void
  redo: () => void
  setTool: (t: Tool) => void
  select: (s: Selection) => void
  setDrawFrom: (p: Pt | null) => void
  setIssues: (i: Issue[]) => void
  saved: (version: number, status: "draft" | "confirmed") => void
  setConflict: (v: boolean) => void
  set: (p: Partial<State>) => void
}

export const useEditor = create<State>((set, get) => ({
  model: null,
  version: 0,
  status: "draft",
  past: [],
  future: [],
  dirty: false,
  tool: "select",
  fixedType: "riser_sewer",
  wallKind: "partition",
  selection: null,
  drawFrom: null,
  issues: [],
  conflict: false,
  scaleGuess: null,
  load: (model, version, status) =>
    set({
      model,
      version,
      status,
      past: [],
      future: [],
      dirty: false,
      selection: null,
      conflict: false,
      // на пустом плане сначала рисуют контур квартиры
      wallKind: model?.walls.some((w) => w.kind === "exterior") ? "partition" : "exterior",
    }),
  apply: (next) => {
    const cur = get().model
    if (!cur) return
    set({ model: next, past: [...get().past, cur].slice(-HISTORY), future: [], dirty: true })
  },
  preview: (next) => set({ model: next }),
  commitDrag: (before) =>
    set({ past: [...get().past, before].slice(-HISTORY), future: [], dirty: true }),
  undo: () => {
    const { past, model, future } = get()
    if (!past.length || !model) return
    set({
      model: past[past.length - 1],
      past: past.slice(0, -1),
      future: [model, ...future],
      dirty: true,
    })
  },
  redo: () => {
    const { past, model, future } = get()
    if (!future.length || !model) return
    set({ model: future[0], past: [...past, model], future: future.slice(1), dirty: true })
  },
  setTool: (tool) => set({ tool, drawFrom: null }),
  select: (selection) => set({ selection }),
  setDrawFrom: (drawFrom) => set({ drawFrom }),
  setIssues: (issues) => set({ issues }),
  saved: (version, status) => set({ version, status, dirty: false }),
  setConflict: (conflict) => set({ conflict }),
  set: (p) => set(p),
}))
