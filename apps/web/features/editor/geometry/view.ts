import type { Pt } from "./index"

/** Видимая часть плана, мм. */
export type View = { x: number; y: number; w: number; h: number }

const MIN_W = 1500
const MAX_W = 60000

/** Меняет масштаб в k раз; точка плана anchor остаётся на своём месте экрана. */
export function zoomView(v: View, k: number, anchor: Pt): View {
  const w = Math.min(Math.max(v.w * k, MIN_W), MAX_W)
  const kk = w / v.w
  return {
    x: anchor.x - (anchor.x - v.x) * kk,
    y: anchor.y - (anchor.y - v.y) * kk,
    w,
    h: v.h * kk,
  }
}

export const middle = ([a, b]: [Pt, Pt]): Pt => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 })

/**
 * Жест двумя пальцами: план растягивается вместе с ними и едет за их серединой.
 * view и from: каким был вид и где стояли пальцы (px экрана) в начале жеста, anchor: точка плана
 * между ними, widthPx: ширина полотна.
 */
export function pinchView(
  view: View,
  from: [Pt, Pt],
  to: [Pt, Pt],
  anchor: Pt,
  widthPx: number,
): View {
  const span = ([a, b]: [Pt, Pt]) => Math.max(1, Math.hypot(a.x - b.x, a.y - b.y))
  const v = zoomView(view, span(from) / span(to), anchor)
  const mm = v.w / widthPx
  const [p, q] = [middle(from), middle(to)]
  return { ...v, x: v.x - (q.x - p.x) * mm, y: v.y - (q.y - p.y) * mm }
}
