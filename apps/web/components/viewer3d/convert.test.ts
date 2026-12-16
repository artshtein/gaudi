import { PerspectiveCamera, ShapeUtils, Vector3 } from "three"
import { describe, expect, it } from "vitest"

import { boxTransform, cameraPreset, floorShape, mm, type Box } from "./convert"

const wall: Box = {
  kind: "wall",
  ref: "w0",
  x: 2000,
  z: 0,
  y0: 0,
  w: 4000,
  d: 200,
  h: 2700,
  yaw: 0,
}

describe("convert", () => {
  it("мм в метры", () => expect(mm(2700)).toBe(2.7))

  it("стена вдоль x", () => {
    const t = boxTransform(wall)
    expect(t.position).toEqual([2, 1.35, 0])
    expect(t.size).toEqual([4, 2.7, 0.2])
    expect(t.rotationY).toBeCloseTo(0)
  })

  it("yaw 45° идёт к +z плана, в three это поворот −π/4", () => {
    expect(boxTransform({ ...wall, yaw: 4500 }).rotationY).toBeCloseTo(-Math.PI / 4)
  })

  it("пол квадрата 4000 даёт 16 м²", () => {
    const pts = [
      { x: 0, y: 0 },
      { x: 4000, y: 0 },
      { x: 4000, y: 4000 },
      { x: 0, y: 4000 },
    ]
    const area = Math.abs(ShapeUtils.area(floorShape(pts).getPoints()))
    expect(area).toBeCloseTo(16)
  })

  it("камера сверху: верх листа вверху кадра, +x плана справа", () => {
    const p = cameraPreset({
      name: "top",
      pos: { x: 0, y: 10000, z: 0 },
      target: { x: 0, y: 0, z: 0 },
    })
    const cam = new PerspectiveCamera(50, 1, 0.05, 100)
    cam.position.set(...p.position)
    cam.lookAt(new Vector3(...p.target))
    cam.updateMatrixWorld()
    expect(new Vector3(0, 0, -3).project(cam).y).toBeGreaterThan(0) // y плана меньше: верх листа
    expect(new Vector3(3, 0, 0).project(cam).x).toBeGreaterThan(0)
  })
})
