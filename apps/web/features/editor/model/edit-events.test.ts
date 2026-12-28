import { beforeEach, describe, expect, it } from "vitest"

import { addWall, scaleByWall, setWallLength } from "../geometry"
import { flat, RECT } from "../geometry/test-model"
import { newEdit } from "./edit-events"
import { useEditor } from "./store"

describe("событие plan_edit_action", () => {
  let seen: (string | null)[] = []
  let stop = () => {}
  beforeEach(() => {
    stop()
    useEditor.getState().load(flat(RECT), 1, "draft")
    seen = []
    stop = useEditor.subscribe((s, p) => {
      const t = newEdit(s, p)
      if (t) seen.push(t)
    })
  })
  const st = () => useEditor.getState()

  it("различает стену, длину, масштаб и удаление", () => {
    const m = flat(RECT)
    st().apply(addWall(m, { x: 0, y: 9000 }, { x: 3000, y: 9000 }, "partition")!)
    st().apply({ ...st().model!, walls: st().model!.walls.slice(0, -1) })
    st().apply(setWallLength(st().model!, m.walls[0].id, 5000))
    st().apply(scaleByWall(st().model!, m.walls[0].id, 7000))
    expect(seen).toEqual(["wall_added", "wall_removed", "wall_changed", "scale"])
  })

  it("не считает отмену, повтор, загрузку и подложку", () => {
    const m = flat(RECT)
    st().apply({ ...m, meta: { ...m.meta, ceiling_height: 3100 } })
    st().undo()
    st().redo()
    st().apply({ ...st().model! })
    st().load(flat(RECT), 2, "draft")
    expect(seen).toEqual(["apartment_changed"])
  })
})
