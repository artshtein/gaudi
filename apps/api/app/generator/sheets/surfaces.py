"""Листы 14-16: полы, плинтусы, потолки с отметками высот (план G4, задача 4).

Заливка помещения по покрытию или типу потолка лежит под стенами; ведомость справа.
"""

from collections.abc import Callable

import pymupdf
from shapely.geometry import LineString
from shapely.ops import polylabel

from app.generator.analyze import RoomPlan, analyze
from app.generator.context import Context
from app.generator.design import Floor
from app.generator.drawing.layout import overlaps, text_box
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Item, Line, Poly, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table
from app.generator.finish import TILE, has_skirting, skirting_spans
from app.generator.geom import side_point
from app.generator.plan.draw import base_drawing, place_labels, room_labels
from app.generator.plan.electric import INWARD, underlay
from app.generator.plan.measure import room_inner
from app.generator.rules import rule
from app.generator.sheets.electric import _legend, _side, light_marks
from app.generator.sheets.furniture import side_text
from app.generator.sheets.zones import renamed
from app.generator.workzone import outline

FLOORS = "План полов: покрытия и раскладка"
SKIRTING = "План плинтусов"
CEILINGS = "План потолков с отметками высот"
CEILING_NAMES = {"stretch": "натяжной матовый", "paint": "окраска", "gkl": "ГКЛ с подсветкой"}


def _fmt(x: float, n: int = 2) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def _room_poly(ctx: Context, room_id: str) -> list[tuple[int, int]]:
    room = next(r for r in ctx.model.rooms if r.id == room_id)
    return [(round(x), round(y)) for x, y in room_inner(ctx.model, room)]


def _with_fills(ctx: Context, scale: int, fills: list[Item]) -> Drawing:
    d = Drawing(list(fills))
    d.add(*base_drawing(ctx.model, scale).items)
    return d


def _swatch(style: str) -> list[Item]:
    return [Poly([(0, 60), (600, 60), (600, 240), (0, 240)], style)]


# ── лист 14 ──────────────────────────────────────────────────────────────────


def materials(floors: list[Floor]) -> list[str]:
    return list(dict.fromkeys(f.material for f in floors))


def floor_rows(ctx: Context) -> tuple[list[list[str]], float]:
    """Ведомость полов: покрытие, помещения, площадь, с запасом. Второе значение: итог, м²."""
    names = {r.id: r.name for r in renamed(ctx).rooms}
    reserve = 1 + float(rule("finish", "floor.reserve")) / 100
    rows = []
    total = 0.0
    for mat in materials(ctx.design.floors):
        mine = [f for f in ctx.design.floors if f.material == mat]
        area = round(sum(f.area_m2 for f in mine), 2)
        total += area
        rooms = ", ".join(dict.fromkeys(names.get(f.room_id, f.room_id) for f in mine))
        rows.append([mat, rooms, _fmt(area), _fmt(area * reserve, 1)])
    return rows, round(total, 2)


def _arrow(c: tuple[int, int], deg: int, scale: int) -> list[Item]:
    """Направление укладки: двусторонняя стрелка 12 мм на бумаге."""
    v = (1, 0) if deg == 0 else (0, 1)
    n = (-v[1], v[0])
    half = 6 * scale
    a = (c[0] - v[0] * half, c[1] - v[1] * half)
    b = (c[0] + v[0] * half, c[1] + v[1] * half)
    h, w = 1.6 * scale, 0.7 * scale

    def head(tip: tuple[int, int], s: int) -> Poly:
        base = (tip[0] - s * v[0] * h, tip[1] - s * v[1] * h)
        return Poly(
            [
                tip,
                (round(base[0] + n[0] * w), round(base[1] + n[1] * w)),
                (round(base[0] - n[0] * w), round(base[1] - n[1] * w)),
            ],
            "arrow",
        )

    return [Line(a, b, "arrow"), head(b, 1), head(a, -1)]


def _thresholds(ctx: Context, plans: dict[str, RoomPlan]) -> list[Item]:
    """Стык покрытий: жирная линия по проёму со стороны плитки."""
    main = {f.room_id: f for f in ctx.design.floors if f.zone != "kitchen_work"}
    out: list[Item] = []
    seen: set[str] = set()
    for rid, plan in plans.items():
        if rid not in main:
            continue
        for g in plan.gaps:
            if g.kind not in ("door", "arch") or g.opening_id in seen:
                continue
            other = next(
                (
                    r
                    for r, p in plans.items()
                    if r != rid and r in main and any(x.opening_id == g.opening_id for x in p.gaps)
                ),
                None,
            )
            if other and main[other].material != main[rid].material:
                seen.add(g.opening_id)
                out.append(
                    Line(
                        side_point(plan.rect, g.side, g.t0),
                        side_point(plan.rect, g.side, g.t1),
                        "threshold",
                    )
                )
    return out


def render_floors(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    floors = ctx.design.floors
    style = {m: f"floor_{i % 6}" for i, m in enumerate(materials(floors))}
    fills: list[Item] = []
    for f in sorted(floors, key=lambda f: f.zone == "kitchen_work"):
        pts = [(p.x, p.y) for p in f.polygon] or _room_poly(ctx, f.room_id)
        fills.append(Poly(pts, style[f.material]))
    d = _with_fills(ctx, scale, fills)
    d.add(*_thresholds(ctx, plans))
    items, texts = room_labels(renamed(ctx), scale, [])
    boxes = [text_box(t, scale) for t in texts]
    rooms = {r.id: r for r in ctx.model.rooms}
    for f in floors:
        if f.zone != "room" or f.material == TILE or f.room_id not in plans:
            continue
        inner = outline(room_inner(ctx.model, rooms[f.room_id]))
        c = inner.centroid
        k = scale
        for dx, dy in (
            (0, 14),
            (0, -14),
            (-16, 0),
            (16, 0),
            (0, 20),
            (0, -20),
            (-16, 14),
            (16, 14),
        ):
            at = (round(c.x + dx * k), round(c.y + dy * k))
            arrow = _arrow(at, f.direction_deg, scale)
            shape = LineString([arrow[0].a, arrow[0].b]).buffer(0.8 * k)  # type: ignore[union-attr]
            if inner.contains(shape) and not any(shape.intersects(b) for b in boxes):
                d.add(*arrow)
                boxes.append(shape)
                break
    d.add(*items, *texts)
    place(page, d, lay.field, scale)
    soft = [f"Лист 14: подписи «{a.text}» и «{b.text}» налезают" for a, b in overlaps(texts, scale)]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    legend = [(_swatch(style[m]), m) for m in style]
    legend.append(([Line((0, 150), (600, 150), "threshold")], "стык покрытий, порожек"))
    legend.append((_arrow((300, 150), 0, 40), "направление укладки"))
    y = _legend(page, x0, y, w, legend)
    rows, total = floor_rows(ctx)
    rows.append(["Итого", "", _fmt(total), ""])
    cols = [("Покрытие", 34 * mm), ("Помещения", w - 70 * mm), ("м²", 16 * mm), ("+10%", 20 * mm)]
    y, fits = table(page, x0, y, cols, rows, row_h=5 * mm, size=6.5)
    if not fits:
        soft.append("Лист 14: ведомость полов не помещается")
    notes = [
        "1. Площади по чистым стенам, с запасом на подрезку 10%.",
        "2. Доска и ламинат вдоль света от окна.",
        "3. Стык разных покрытий в створе двери, порожек в цвет покрытия.",
        f"4. Пирог пола {rule('finish', 'floor.build_up')} мм от плиты перекрытия.",
    ]
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


# ── лист 15 ──────────────────────────────────────────────────────────────────


def skirting_rows(ctx: Context) -> tuple[list[list[str]], int]:
    names = {r.id: r.name for r in renamed(ctx).rooms}
    by_room: dict[str, tuple[str, int]] = {}
    for s in ctx.design.skirting:
        kind, total = by_room.get(s.room_id, (s.type, 0))
        by_room[s.room_id] = (kind, total + s.length_mm)
    rows = [[names.get(r, r), k, _fmt(mm_ / 1000, 1)] for r, (k, mm_) in by_room.items()]
    return rows, sum(t for _, t in by_room.values())


def render_skirting(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d = base_drawing(ctx.model, scale)
    d.add(*underlay(ctx.design.furniture))
    off = round(0.5 * scale)
    for plan in plans.values():
        if not has_skirting(plan):
            continue
        for side, spans in skirting_spans(plan, ctx.design).items():
            n = INWARD[side]
            for a, b in spans:
                pa, pb = side_point(plan.rect, side, a), side_point(plan.rect, side, b)
                d.add(
                    Line(
                        (pa[0] + n[0] * off, pa[1] + n[1] * off),
                        (pb[0] + n[0] * off, pb[1] + n[1] * off),
                        "skirting",
                    )
                )
    items, texts = room_labels(renamed(ctx), scale, [])
    d.add(*items, *texts)
    place(page, d, lay.field, scale)
    soft = [f"Лист 15: подписи «{a.text}» и «{b.text}» налезают" for a, b in overlaps(texts, scale)]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    y = _legend(page, x0, y, w, [([Line((0, 150), (600, 150), "skirting")], "плинтус")])
    rows, total = skirting_rows(ctx)
    reserve = 1 + float(rule("finish", "floor.reserve")) / 100
    rows.append(["Итого", f"с запасом {_fmt(total * reserve / 1000, 1)} м", _fmt(total / 1000, 1)])
    cols = [("Помещение", 30 * mm), ("Плинтус", w - 50 * mm), ("м", 20 * mm)]
    y, fits = table(page, x0, y, cols, rows, row_h=5 * mm, size=7)
    if not fits:
        soft.append("Лист 15: ведомость плинтусов не помещается")
    notes = [
        f"1. Плинтус высотой {rule('finish', 'skirting.h')} мм, по стенам без дверных проёмов.",
        "2. За встроенными шкафами и кухонным гарнитуром плинтус не ставится.",
        "3. В санузлах плинтуса нет: плитка на стене до пола.",
    ]
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


# ── лист 16 ──────────────────────────────────────────────────────────────────


LIGHT_R = {"ceiling": 2.8, "pendant": 2.4, "floor": 1.8, "spot": 1.2}  # радиус знака, мм на бумаге


def _light_places(ctx: Context, scale: int) -> list[Text]:
    """Невидимые подписи на месте светильников: подписи помещений их обходят."""
    out = []
    for x in ctx.design.electric.lights:
        r = LIGHT_R.get(x.kind)
        if r:
            at = (x.position.x, round(x.position.y + r * scale))
            out.append(Text(at, "Ш", 2 * r / 0.75, anchor="middle"))
    return out


def level_text(level: int) -> str:
    return f"+{_fmt(level / 1000, 3)}"


def render_ceilings(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    ceilings = ctx.design.ceilings
    fills: list[Item] = [Poly(_room_poly(ctx, c.room_id), f"ceil_{c.type}") for c in ceilings]
    d = _with_fills(ctx, scale, fills)
    niche = int(rule("finish", "ceiling.curtain_niche"))
    for c in ceilings:
        plan = plans.get(c.room_id)
        if not c.curtain_niche or plan is None:
            continue
        for side in dict.fromkeys(
            g.side for g in plan.gaps if g.kind in ("window", "balcony_door")
        ):
            n = INWARD[side]
            L = plan.rect.w if side in ("N", "S") else plan.rect.h
            pa, pb = side_point(plan.rect, side, 0), side_point(plan.rect, side, L)
            d.add(
                Line(
                    (pa[0] + n[0] * niche, pa[1] + n[1] * niche),
                    (pb[0] + n[0] * niche, pb[1] + n[1] * niche),
                    "niche",
                )
            )
    for x in ctx.design.electric.lights:
        if x.room_id in plans:
            d.add(*light_marks(ctx, plans[x.room_id], x, scale))
    held = _light_places(ctx, scale)
    items, texts = room_labels(renamed(ctx), scale, held)
    cands: list[list[Text]] = []
    for c in ceilings:
        room = next(r for r in ctx.model.rooms if r.id == c.room_id)
        poly = outline(room_inner(ctx.model, room))
        p = polylabel(poly, tolerance=10)
        k = scale
        cands.append(
            [
                Text(
                    (round(p.x + dx * k), round(p.y + dy * k)),
                    level_text(c.level_mm),
                    2.2,
                    anchor="middle",
                    bold=True,
                )
                for dx, dy in ((0, 7), (0, -6), (0, 10), (-14, 0), (14, 0), (0, 13))
            ]
        )
    levels = place_labels(cands, scale, texts + held)
    d.add(*items, *texts, *levels)
    place(page, d, lay.field, scale)
    every = texts + levels
    soft = [f"Лист 16: подписи «{a.text}» и «{b.text}» налезают" for a, b in overlaps(every, scale)]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    kinds = list(dict.fromkeys(c.type for c in ceilings))
    legend = [(_swatch(f"ceil_{k}"), f"потолок: {CEILING_NAMES[k]}") for k in kinds]
    if any(c.curtain_niche for c in ceilings):
        legend.append(([Line((0, 150), (600, 150), "niche")], f"ниша для штор {niche} мм"))
    y = _legend(page, x0, y, w, legend)
    fit_text(
        page,
        pymupdf.Rect(x0, y - 2 * mm, x0 + w, y + 3 * mm),
        "+2,590: отметка потолка от чистого пола, м",
        7,
    )
    y += 4 * mm
    names = {r.id: r.name for r in renamed(ctx).rooms}
    rows = [
        [
            names.get(c.room_id, c.room_id),
            CEILING_NAMES[c.type],
            level_text(c.level_mm),
            _fmt(c.area_m2),
        ]
        for c in ceilings
    ]
    rows.append(["Итого", "", "", _fmt(sum(c.area_m2 for c in ceilings))])
    cols = [("Помещение", 30 * mm), ("Потолок", w - 68 * mm), ("Отметка", 20 * mm), ("м²", 18 * mm)]
    y, fits = table(page, x0, y, cols, rows, row_h=5 * mm, size=7)
    if not fits:
        soft.append("Лист 16: ведомость потолков не помещается")
    m = ctx.model.meta
    notes = [
        f"1. Высота по обмеру {m.ceiling_height} мм от "
        + ("чернового" if m.ceiling_height_ref == "rough_floor" else "чистого")
        + " пола.",
        f"2. Натяжной потолок ниже плиты на {rule('finish', 'ceiling.stretch_drop')} мм,"
        f" ГКЛ на {rule('finish', 'ceiling.gkl_drop')} мм.",
        "3. Светильники по листу 17, закладные под них до монтажа потолка.",
    ]
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


RENDER: dict[str, tuple[str, Callable[..., list[str]]]] = {
    "14": (FLOORS, render_floors),
    "15": (SKIRTING, render_skirting),
    "16": (CEILINGS, render_ceilings),
}
