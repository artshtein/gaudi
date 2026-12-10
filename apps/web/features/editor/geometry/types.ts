import type { Schemas } from "@/lib/http"

/** Модель квартиры с заполненными значениями по умолчанию (все размеры в мм). */
export type Pt = { x: number; y: number }
export type WallKind = "exterior" | "interior" | "partition"
export type Wall = Required<Omit<Schemas["Wall"], "height" | "confidence">> & {
  height?: number | null
  confidence?: number | null
}
export type OpeningType = Schemas["Opening"]["type"]
export type Swing = NonNullable<Schemas["Opening"]["swing"]>
export type Opening = Required<Omit<Schemas["Opening"], "confidence">> & {
  confidence?: number | null
}
export type RoomType = Schemas["Room"]["type"]
export type Room = Schemas["Room"] & { number: string | null; area_m2: number | null; wet: boolean }
export type FixedType = Schemas["Fixed"]["type"]
export type Fixed = Required<Schemas["Fixed"]>
export type Underlay = Required<Schemas["Underlay"]>
export type Meta = Required<Omit<Schemas["Meta"], "underlay">> & { underlay: Underlay | null }

export type Model = {
  schema_version: string
  units: "mm"
  meta: Meta
  walls: Wall[]
  openings: Opening[]
  rooms: Room[]
  fixed: Fixed[]
  dimensions: Schemas["Dimension"][]
}

export type Issue = Schemas["IssueOut"]

export const ROOM_LABELS: Record<RoomType, string> = {
  hallway: "Прихожая",
  corridor: "Коридор",
  kitchen: "Кухня",
  kitchen_living: "Кухня-гостиная",
  living: "Гостиная",
  bedroom: "Спальня",
  kids: "Детская",
  office: "Кабинет",
  wardrobe: "Гардеробная",
  storage: "Кладовая",
  bathroom: "Ванная",
  toilet: "Туалет",
  bathroom_combined: "Санузел",
  laundry: "Постирочная",
  balcony: "Балкон",
  loggia: "Лоджия",
  other: "Помещение",
}

export const FIXED_LABELS: Record<FixedType, string> = {
  riser_sewer: "Стояк канализации",
  riser_water: "Стояк воды",
  vent_shaft: "Вентшахта",
  vent_hole: "Вентотверстие",
  column: "Колонна",
  electric_panel: "Электрощит",
  lowvoltage_panel: "Слаботочный щит",
  radiator: "Радиатор",
  convector: "Конвектор",
  gas_pipe: "Газовая труба",
  ac_outlet: "Выход кондиционера",
  water_meter: "Счётчики воды",
}

export const WALL_KIND_LABELS: Record<WallKind, string> = {
  exterior: "Наружная",
  interior: "Внутренняя",
  partition: "Перегородка",
}

export const OPENING_LABELS: Record<OpeningType, string> = {
  door: "Дверь",
  window: "Окно",
  balcony_door: "Балконная дверь",
  arch: "Проём без двери",
}

export const WET_ROOMS = new Set<RoomType>([
  "bathroom",
  "toilet",
  "bathroom_combined",
  "laundry",
  "kitchen",
  "kitchen_living",
])
export const OUTDOOR_ROOMS = new Set<RoomType>(["balcony", "loggia"])
