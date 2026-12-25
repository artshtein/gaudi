"""Лист 3: обмерный план с экспликацией (SPEC 14, скилл gaudi-drawing)."""

import pymupdf

from app.domain.apartment.model import OUTDOOR_ROOMS
from app.generator.context import PlanContext
from app.generator.drawing.layout import overlaps
from app.generator.drawing.pdf import SCALES, pick_scale, place
from app.generator.drawing.primitives import Circle, Drawing, Line, Path, Poly
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table
from app.generator.plan.draw import fixed_items, measure_drawing, room_number
from app.generator.sheets.sheet_list import notes

TITLE = "Обмерный план с экспликацией"
MARGIN_MM = 1500  # запас вокруг стен под подписи окон, мм модели

# условные обозначения: (ключ, подпись); оборудование показываем, только если оно есть в плане
LEGEND_BASE = [
    ("wall_bearing", "Несущие и наружные стены"),
    ("wall_partition", "Перегородки"),
    ("window", "Окно"),
    ("door", "Дверной проём"),
]
LEGEND_FIXED = {
    "riser_sewer": "Стояк канализации",
    "riser_water": "Стояк ХВС, ГВС",
    "vent_shaft": "Вентшахта",
    "vent_hole": "Вентотверстие",
    "electric_panel": "Электрощит",
    "lowvoltage_panel": "Слаботочный щит",
    "radiator": "Радиатор",
    "convector": "Конвектор",
    "column": "Колонна",
    "gas_pipe": "Газовая труба",
    "ac_outlet": "Выход под кондиционер",
    "water_meter": "Счётчики воды",
}


def scale_for(ctx: PlanContext, field: pymupdf.Rect, scales: tuple[int, ...] = SCALES) -> int:
    box = Drawing(
        [Poly([(w.start.x, w.start.y), (w.end.x, w.end.y)]) for w in ctx.model.walls]
    ).bbox()
    if box is None:
        return 50
    size = (box[2] - box[0] + 2 * MARGIN_MM, box[3] - box[1] + 2 * MARGIN_MM)
    return pick_scale(size, (field.width / PT_PER_MM, field.height / PT_PER_MM), scales)


def _legend_symbol(key: str) -> Drawing:
    """Символ 10×5 мм на бумаге (в десятых долях мм, масштаб 10)."""
    box = [(0, 0), (100, 0), (100, 50), (0, 50)]
    if key in ("wall_bearing", "wall_partition"):
        return Drawing([Path([[(0, 15), (100, 15), (100, 35), (0, 35)]], key)])
    if key == "window":
        return Drawing(
            [Path([[(0, 15), (20, 15), (20, 35), (0, 35)]], "wall_bearing"),
             Path([[(80, 15), (100, 15), (100, 35), (80, 35)]], "wall_bearing"),
             *[Line((20, y), (80, y), "thin") for y in (19, 25, 31)]]
        )  # fmt: skip
    if key == "door":
        from math import pi

        from app.generator.drawing.primitives import arc_points

        return Drawing(
            [Path([[(0, 40), (20, 40), (20, 50), (0, 50)]], "wall_partition"),
             Path([[(80, 40), (100, 40), (100, 50), (80, 50)]], "wall_partition"),
             Line((20, 40), (20, 0), "opening"),
             Poly(arc_points((20, 40), 40, -pi / 2, 0), "swing", closed=False)]
        )  # fmt: skip
    from app.domain.apartment.model import Fixed, Point, Size

    f = Fixed(id="l", type=key, position=Point(x=50, y=25), size=Size(w=40, d=40))  # type: ignore[arg-type]
    if key in (
        "radiator",
        "convector",
        "electric_panel",
        "lowvoltage_panel",
        "ac_outlet",
        "water_meter",
    ):
        f.size = Size(w=80, d=30)
    items, _ = fixed_items(f, 10)
    if key in ("riser_water", "riser_sewer"):
        items = [Circle((50, 25), 10 if key == "riser_water" else 16, key)]
    if key == "gas_pipe":
        items = [Circle((50, 25), 14, "gas")]
    return Drawing([Poly(box, "paper"), *items])


def render(doc: pymupdf.Document, ctx: PlanContext, meta: SheetMeta) -> list[str]:
    """Рисует лист, возвращает замечания для отчёта (наложения подписей)."""
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    drawing, texts = measure_drawing(ctx.model, scale)
    soft = [
        f"Лист 3: подписи «{a.text}» и «{b.text}» налезают друг на друга"
        for a, b in overlaps(texts, scale)
    ]
    place(page, drawing, lay.field, scale)

    mm = PT_PER_MM
    side = lay.side
    x0, w = side.x0 + 3 * mm, side.width - 6 * mm
    y = side.y0 + 3 * mm

    # экспликация
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Экспликация помещений", 9.5, bold=True)
    y += 7 * mm
    rows = [
        [room_number(ctx.model, r), r.name, f"{r.area_m2 or 0:.2f}".replace(".", ",")]
        for r in ctx.model.rooms
    ]
    total = f"{ctx.area_m2:.2f}".replace(".", ",")
    rows.append(["", "Общая площадь", total])
    if any(r.type in OUTDOOR_ROOMS for r in ctx.model.rooms):
        rows.append(["", "Балконы и лоджии в общую площадь не входят", ""])
    cols = [("№", 10 * mm), ("Наименование", w - 32 * mm), ("Площадь, м²", 22 * mm)]
    y, _ = table(page, x0, y, cols, rows, row_h=5.5 * mm, size=7.5)
    y += 6 * mm

    # условные обозначения
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Условные обозначения", 9.5, bold=True)
    y += 8 * mm
    present = {f.type for f in ctx.model.fixed}
    legend = LEGEND_BASE + [(k, v) for k, v in LEGEND_FIXED.items() if k in present]
    for key, label in legend:
        place(page, _legend_symbol(key), pymupdf.Rect(x0, y, x0 + 12 * mm, y + 6 * mm), 10)
        fit_text(page, pymupdf.Rect(x0 + 14 * mm, y + 0.5 * mm, x0 + w, y + 6 * mm), label, 7.5)
        y += 6.5 * mm
    y += 4 * mm

    # примечание
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Примечание", 9.5, bold=True)
    y += 7 * mm
    extra = [f"{len(notes(ctx)) + 1}. Размеры на плане внутренние, от черновой отделки стен."]
    fit_text(
        page, pymupdf.Rect(x0, y, x0 + w, side.y1 - 2 * mm), "\n".join(notes(ctx) + extra), 7.5
    )
    return soft
