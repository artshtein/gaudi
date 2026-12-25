import type { Model, Opening, Pt, Room, Wall } from "./types"

/** Заготовки модели для тестов геометрии. */
export const pt = (x: number, y: number): Pt => ({ x, y })

export const wall = (id: string, start: Pt, end: Pt, patch: Partial<Wall> = {}): Wall => ({
  id,
  start,
  end,
  thickness: 200,
  height: null,
  kind: "exterior",
  load_bearing: "unknown",
  material: "unknown",
  confidence: null,
  ...patch,
})

export const opening = (id: string, wall_id: string, offset: number, width: number): Opening => ({
  id,
  type: "door",
  wall_id,
  offset,
  width,
  height: 2100,
  sill_height: 0,
  swing: "left_in",
  radiator_below: false,
  confidence: null,
})

export const room = (id: string, polygon: Pt[], patch: Partial<Room> = {}): Room => ({
  id,
  number: "01",
  name: "Гостиная",
  type: "living",
  polygon,
  area_m2: null,
  wet: false,
  confidence: null,
  ...patch,
})

/** Стены по замкнутому контуру и одно помещение внутри. */
export function flat(polygon: Pt[], patch: Partial<Model> = {}): Model {
  return {
    schema_version: "1.0",
    units: "mm",
    meta: {
      source: "manual",
      template_id: null,
      ceiling_height: 2700,
      ceiling_height_ref: "rough_floor",
      declared_area_m2: null,
      floor: null,
      north_angle_deg: null,
      underlay: null,
    },
    walls: polygon.map((p, i) => wall(`w${i + 1}`, p, polygon[(i + 1) % polygon.length])),
    openings: [],
    rooms: [room("r1", polygon)],
    fixed: [],
    dimensions: [],
    ...patch,
  }
}

export const RECT = [pt(0, 0), pt(6000, 0), pt(6000, 4000), pt(0, 4000)]
/** Буква «П» ножками вниз: горизонталь через ножки режет контур на три части. */
export const U_SHAPE = [
  pt(0, 0),
  pt(9000, 0),
  pt(9000, 6000),
  pt(6000, 6000),
  pt(6000, 3000),
  pt(3000, 3000),
  pt(3000, 6000),
  pt(0, 6000),
]
