"""Лист 7: план мебели с размерами и привязками от стен (SPEC 14)."""

import pymupdf

from app.generator.analyze import analyze
from app.generator.checks import footprint
from app.generator.context import Context
from app.generator.design import Furniture
from app.generator.drawing.board import Board
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Item, Line, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table
from app.generator.geom import Rect
from app.generator.plan.draw import TICK, base_board, dim_spots
from app.generator.plan.furniture import symbol
from app.generator.plan.measure import round5
from app.generator.sheets.furniture import furniture_drawing, number_spots, positions, side_text

TITLE = "План мебели с размерами и привязками"
BOUND_KITCHEN = ("kitchen_sink", "kitchen_hob", "kitchen_fridge")
MIN_MM = 20  # ближе к стене считаем вплотную


def _dim(
    a: tuple[int, int], b: tuple[int, int], scale: int, spots: bool = False
) -> tuple[list[Item], list[Text]]:
    """Размерная линия a-b с засечками и подпись по обе стороны от середины; spots: ещё и
    запасные места вдоль линии, когда место выбирает доска."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = abs(dx) + abs(dy)
    u = (dx / length, dy / length)
    n = (-u[1], u[0])
    k = TICK * scale
    t = ((u[0] + n[0]) * 0.7, (u[1] + n[1]) * 0.7)
    items: list[Item] = [Line(a, b, "dim")]
    for p in (a, b):
        items.append(
            Line(
                (round(p[0] - t[0] * k), round(p[1] - t[1] * k)),
                (round(p[0] + t[0] * k), round(p[1] + t[1] * k)),
                "dim",
            )
        )
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    label = str(round5(length))
    cands = dim_spots(mid, u, (n, (-n[0], -n[1])), label, length, scale)
    return items, cands if spots else cands[:2]


def bindings(f: Furniture, room: Rect, scale: int) -> tuple[list[Item], list[list[Text]]]:
    """Привязка корпуса к ближайшей стене по X и по Y (если не вплотную)."""
    r = footprint(f)
    cx, cy = r.center
    items: list[Item] = []
    cands: list[list[Text]] = []
    left, right = r.x0 - room.x0, room.x1 - r.x1
    if min(left, right) > MIN_MM:
        a, b = ((room.x0, cy), (r.x0, cy)) if left <= right else ((r.x1, cy), (room.x1, cy))
        its, ts = _dim(a, b, scale, spots=True)
        items += its
        cands.append(ts)
    top, bottom = r.y0 - room.y0, room.y1 - r.y1
    if min(top, bottom) > MIN_MM:
        a, b = ((cx, room.y0), (cx, r.y0)) if top <= bottom else ((cx, r.y1), (cx, room.y1))
        its, ts = _dim(a, b, scale, spots=True)
        items += its
        cands.append(ts)
    return items, cands


def plate(ctx: Context, scale: int) -> tuple[Drawing, Board]:
    drawing, _ = furniture_drawing(ctx, scale, numbers=False)
    board = base_board(ctx.model, scale)
    for f in ctx.design.furniture:
        board.cross(symbol(f), 0.5)
    plans = analyze(ctx.model)
    cands: list[list[Text]] = []
    for f in ctx.design.furniture:
        plan = plans.get(f.room_id)
        if plan is None or not plan.has_zone:
            continue
        if f.type == "bedside" or (f.type.startswith("kitchen_") and f.type not in BOUND_KITCHEN):
            continue
        its, cs = bindings(f, plan.rect, scale)
        drawing.add(*its)
        board.cross(its, 2.0)
        cands += cs
    for one in sorted(cands, key=lambda cs: int(cs[0].text)):  # у коротких меньше свободных мест
        board.put(one)
    for spots in number_spots(ctx, scale):
        board.put(spots)
    drawing.add(*board.texts)
    return drawing, board


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    drawing, board = plate(ctx, scale)
    soft = [f"Лист 7: {p}" for p in board.problems()]
    place(page, drawing, lay.field, scale)

    mm = PT_PER_MM
    side = lay.side
    x0, w = side.x0 + 3 * mm, side.width - 6 * mm
    y = side.y0 + 3 * mm
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Мебель", 9.5, bold=True)
    y += 7 * mm
    rows = [[str(p.num), p.name, p.size] for p in positions(ctx)]
    cols = [("№", 8 * mm), ("Наименование", w - 38 * mm), ("Размер, мм", 30 * mm)]
    y, _ = table(page, x0, y, cols, rows, row_h=5 * mm, size=7)
    y += 6 * mm
    notes = [
        "1. Привязки от черновой отделки стен до корпуса мебели, мм, округлены до 5 мм.",
        "2. Предметы без привязки стоят вплотную к стене.",
        "3. Размеры уточнить по месту до заказа мебели.",
    ]
    side_text(page, x0, y, w, side.y1 - 2 * mm, "Примечание", notes)
    return soft
