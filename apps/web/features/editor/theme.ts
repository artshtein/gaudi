/**
 * Оформление чертежа по скиллу gaudi-drawing (образец: схема обмера из docs/EXAMPLES.md).
 * Это может менять фронтендер; геометрию в features/editor/geometry трогать нельзя.
 */
export const drawingTheme = {
  paper: "#ffffff",
  wallBearing: "#6b6b6b",
  wallPartition: "#9a9a9a",
  roomFill: "#f6f5f2",
  roomWetFill: "#eef3f6",
  roomStroke: "#d8d6d0",
  dimension: "#3a3a3a",
  label: "#222222",
  muted: "#7a7a7a",
  opening: "#3a3a3a",
  select: "#2563eb",
  error: "#dc2626",
  warning: "#d97706",
  // размеры шрифтов и отступы в мм модели (при масштабе 1:50 на листе 2,5 мм ≈ 125 мм модели)
  dimFont: 120,
  labelFont: 170,
  smallFont: 95,
  dimGap: 380,
  dimGap2: 680,
  tick: 60,
  dimStroke: 8,
  thinStroke: 6,
}

export const fixedStyle: Record<string, { fill: string; stroke: string; label?: string }> = {
  riser_sewer: { fill: "#9ca3af", stroke: "#4b5563" },
  riser_water: { fill: "#1f2937", stroke: "#1f2937" },
  vent_shaft: { fill: "#ffffff", stroke: "#374151" },
  vent_hole: { fill: "#ffffff", stroke: "#374151" },
  column: { fill: "#6b6b6b", stroke: "#374151" },
  electric_panel: { fill: "#d9f99d", stroke: "#4d7c0f", label: "ЩК" },
  lowvoltage_panel: { fill: "#bae6fd", stroke: "#0369a1", label: "СЩ" },
  radiator: { fill: "#ffffff", stroke: "#374151" },
  convector: { fill: "#ffffff", stroke: "#374151" },
  gas_pipe: { fill: "#fde68a", stroke: "#b45309", label: "Г" },
  ac_outlet: { fill: "#ffffff", stroke: "#0369a1", label: "К" },
  water_meter: { fill: "#e0f2fe", stroke: "#0369a1", label: "СВ" },
}
