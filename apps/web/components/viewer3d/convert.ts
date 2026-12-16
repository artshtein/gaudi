import { Shape } from "three"

import type { Schemas } from "@/lib/http"

export type Scene = Schemas["Scene"]
export type Box = Schemas["Box"]
export type Camera = Schemas["Camera"]
type Point = Schemas["Point"]

/** Сцена приходит в целых мм (x и z по плану, y вверх), three работает в метрах. */
export const mm = (v: number): number => v / 1000

export function boxTransform(b: Box): {
  position: [number, number, number]
  rotationY: number
  size: [number, number, number]
} {
  return {
    position: [mm(b.x), mm((b.y0 ?? 0) + b.h / 2), mm(b.z)],
    // yaw от +x к +z; rotation.y в three поворачивает +x к −z, поэтому знак обратный
    rotationY: -(((b.yaw ?? 0) / 100) * Math.PI) / 180,
    size: [mm(b.w), mm(b.h), mm(b.d)],
  }
}

/** Контур пола в плоскости XY; меш кладётся rotation.x = −π/2, поэтому y фигуры = −z. */
export function floorShape(points: Point[]): Shape {
  const s = new Shape()
  points.forEach((p, i) => (i ? s.lineTo(mm(p.x), -mm(p.y)) : s.moveTo(mm(p.x), -mm(p.y))))
  s.closePath()
  return s
}

/** Пресет камеры в метрах. Камера сверху сдвинута на 1 мм к +z: строго вертикальный lookAt
 * даёт случайный поворот вокруг вертикали. Камера смотрит чуть в сторону −z, поэтому верх
 * кадра это −z, то есть верх листа плана, а +x плана справа. */
export function cameraPreset(c: Camera): {
  position: [number, number, number]
  target: [number, number, number]
} {
  const dz = c.name === "top" ? 1 : 0
  return {
    position: [mm(c.pos.x), mm(c.pos.y), mm(c.pos.z + dz)],
    target: [mm(c.target.x), mm(c.target.y), mm(c.target.z)],
  }
}
