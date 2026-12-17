/** Цвета сцены: стены светлые, пол по типу помещения, мебель по группе предмета,
 * оборудование (стояки, щиты, радиаторы) холодным серо-синим, верхние шкафы как кухня.
 * Цвет из проекта (отделка стен по ведомости, тон покрытия пола) главнее палитры. */
export const WALL = "#e7e3dd"
export const PARTITION = "#d9d3ca"

const WET = new Set(["bathroom", "toilet", "bathroom_combined", "laundry"])
const OUTDOOR = new Set(["balcony", "loggia"])

export function floorColor(type: string, color?: string | null): string {
  if (color) return color
  if (WET.has(type)) return "#cfd8dc"
  if (OUTDOOR.has(type)) return "#d7d2c8"
  if (type === "kitchen" || type === "kitchen_living") return "#d8c9b4"
  if (type === "hallway" || type === "corridor") return "#cbbfae"
  return "#c9ab88"
}

const GROUPS: [RegExp, string][] = [
  [/bed|sofa|armchair|pouf/, "#9aa7b8"],
  [/wardrobe|shelf|rack|cabinet|dresser|chest|closet|storage/, "#b8a48a"],
  [/kitchen|fridge|stove|oven|dishwasher|sink|hood/, "#a3aaa4"],
  [/bath|shower|toilet|wc|washer|basin|boiler/, "#e9edf0"],
  [/table|desk|chair|stool/, "#a88f74"],
]

export function furnitureColor(type: string): string {
  return GROUPS.find(([re]) => re.test(type))?.[1] ?? "#b5aea4"
}

export const FIXED = "#7d8a96"
export const RISER = "#5f6b78"
export const KITCHEN_UPPER = "#b9bfb9"

export const FINISH = WALL

export function boxColor(kind: string, ref: string, color?: string | null): string {
  if (color) return color
  if (kind === "finish") return FINISH
  if (kind === "wall") return WALL
  if (kind === "partition") return PARTITION
  if (kind === "fixed") return /riser|gas_pipe/.test(ref) ? RISER : FIXED
  if (kind === "kitchen_upper") return KITCHEN_UPPER
  return furnitureColor(ref)
}
