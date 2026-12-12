"""Листы 21, 22, 30: план отделки стен с ведомостью, схема развёрток, сводная ведомость материалов
(план G5, задача 4)."""

import pymupdf

from app.generator.analyze import RoomPlan, analyze
from app.generator.context import Context
from app.generator.design import WallFinish
from app.generator.drawing.layout import overlaps
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Anchor, Item, Line, Poly, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import table
from app.generator.elevations import wall_number
from app.generator.geom import Side, side_length, side_point
from app.generator.plan.draw import base_drawing, place_labels, room_labels
from app.generator.plan.electric import INWARD
from app.generator.plan.elevation import code_style
from app.generator.rules import rule
from app.generator.sheets.electric import _legend, _side
from app.generator.sheets.elevation import code_label
from app.generator.sheets.furniture import side_text
from app.generator.sheets.surfaces import CEILING_NAMES, floor_rows, skirting_rows

WALLS = "План отделки стен с ведомостью"
SCHEME = "Схема развёрток"
SUMMARY = "Сводная ведомость материалов"


def _fmt(x: float, n: int = 2) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def _side_of(plan: RoomPlan, wall_id: str) -> Side | None:
    return next((s for s, w in plan.wall_ids.items() if w == wall_id), None)


def _along(
    plan: RoomPlan, side: Side, a: int, b: int, off: int
) -> tuple[tuple[int, int], tuple[int, int]]:
    n = INWARD[side]
    pa, pb = side_point(plan.rect, side, a), side_point(plan.rect, side, b)
    return (pa[0] + n[0] * off, pa[1] + n[1] * off), (pb[0] + n[0] * off, pb[1] + n[1] * off)


def wall_rows(ctx: Context) -> tuple[list[list[str]], float]:
    """Ведомость отделки стен по кодам: код, материал и цвет, помещения, м². Второе: итог."""
    names = {r.id: r.name for r in ctx.model.rooms}
    by_code: dict[str, list[WallFinish]] = {}
    for w in ctx.design.walls_finish:
        by_code.setdefault(w.code, []).append(w)
    rows = []
    total = 0.0
    for code in sorted(by_code, key=lambda c: int(c.split("-")[-1])):
        ws = by_code[code]
        area = round(sum(w.area_m2 for w in ws), 2)
        total += area
        rooms = ", ".join(dict.fromkeys(names.get(w.room_id, w.room_id) for w in ws))
        rows.append([code, code_label(ws[0]).split(": ", 1)[1], rooms, _fmt(area)])
    return rows, round(total, 2)


# ── лист 21 ──────────────────────────────────────────────────────────────────


def wall_notes() -> list[str]:
    """Примечание листа 21: числа из правил отделки, санузел по walls.bath_tile_full."""
    return [
        "1. Площади стен до отметки потолка за вычетом проёмов, без запаса.",
        f"2. Фартук от столешницы на {rule('finish', 'walls.backsplash_h')} мм вверх.",
        "3. Санузел: "
        + (
            "плитка до потолка"
            if rule("finish", "walls.bath_tile_full")
            else f"плитка до {rule('finish', 'walls.bath_tile_h')} мм, выше влагостойкая краска"
        )
        + f", гидроизоляция пола с заходом на стены {rule('finish', 'walls.waterproof_up')} мм.",
        "4. Цвета NCS сверить по веерам перед закупкой.",
    ]


def render_walls(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d = base_drawing(ctx.model, scale)
    k = scale
    cands: list[list[Text]] = []
    for wf in ctx.design.walls_finish:
        plan = plans.get(wf.room_id)
        side = _side_of(plan, wf.wall_id) if plan else None
        if plan is None or side is None:
            continue
        off = round((1.6 if wf.zone == "backsplash" else 0.6) * k)
        a, b = _along(plan, side, wf.a, wf.b, off)
        d.add(Line(a, b, code_style(wf.code, line=True)))
        if wf.zone in ("main", "tile", "accent"):
            L = side_length(plan.rect, side)
            n = INWARD[side]
            cands.append(
                [
                    Text(
                        (round(p[0] + n[0] * 3.5 * k), round(p[1] + n[1] * 3.5 * k + 0.6 * k)),
                        wf.code,
                        1.8,
                        anchor="middle",
                    )
                    for t in (L // 2, L // 3, 2 * L // 3)
                    for p in [side_point(plan.rect, side, t)]
                ]
            )
    items, rtexts = room_labels(ctx.model, scale, [])
    codes = place_labels(cands, scale, rtexts)
    d.add(*items, *rtexts, *codes)
    place(page, d, lay.field, scale)
    soft = [
        f"Лист 21: подписи «{a.text}» и «{b.text}» налезают"
        for a, b in overlaps(rtexts + codes, scale)
    ]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    swatch = [(0, 150), (600, 150)]
    seen: dict[str, WallFinish] = {}
    for f in ctx.design.walls_finish:
        seen.setdefault(f.code, f)
    legend: list[tuple[list[Item], str]] = [
        ([Line(swatch[0], swatch[1], code_style(c, line=True))], code_label(f))
        for c, f in sorted(seen.items(), key=lambda kv: int(kv[0].split("-")[-1]))
    ]
    y = _legend(page, x0, y, w, legend)
    rows, total = wall_rows(ctx)
    rows.append(["", "Итого", "", _fmt(total)])
    cols = [("Код", 12 * mm), ("Материал", 40 * mm), ("Помещения", w - 68 * mm), ("м²", 16 * mm)]
    y, fits = table(page, x0, y, cols, rows, row_h=5 * mm, size=6.5)
    if not fits:
        soft.append("Лист 21: ведомость отделки не помещается")
    notes = wall_notes()
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


# ── лист 22 ──────────────────────────────────────────────────────────────────


def render_scheme(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d = base_drawing(ctx.model, scale)
    k = scale
    items, rtexts = room_labels(ctx.model, scale, [])
    cands: list[list[Text]] = []
    for e in ctx.design.elevations:
        plan = plans.get(e.room_id)
        if plan is None:
            continue
        side: Side = e.side  # type: ignore[assignment]
        L = side_length(plan.rect, side)
        n = INWARD[side]
        tip = side_point(plan.rect, side, L // 2)
        tip = (round(tip[0] + n[0] * 2 * k), round(tip[1] + n[1] * 2 * k))
        base = (tip[0] + n[0] * 3 * k, tip[1] + n[1] * 3 * k)
        u = (-n[1], n[0])
        d.add(
            Poly(
                [
                    tip,
                    (round(base[0] + u[0] * 1.6 * k), round(base[1] + u[1] * 1.6 * k)),
                    (round(base[0] - u[0] * 1.6 * k), round(base[1] - u[1] * 1.6 * k)),
                ],
                "elev_marker",
            )
        )
        label = f"{e.number}/{e.sheet}"
        if side in ("N", "S"):  # подпись под или над знаком, по центру
            cands.append(
                [
                    Text(
                        (
                            round(base[0]),
                            round(base[1] + n[1] * dk * k + (0.7 if n[1] > 0 else -0.2) * k * 3),
                        ),
                        label,
                        2.2,
                        anchor="middle",
                        bold=True,
                    )
                    for dk in (1.5, 3.5, 5.5)
                ]
            )
        else:  # сбоку от знака, от него в глубь помещения
            anchor: Anchor = "start" if n[0] > 0 else "end"
            cands.append(
                [
                    Text(
                        (round(base[0] + n[0] * dk * k), round(base[1] + dy * k)),
                        label,
                        2.2,
                        anchor=anchor,
                        bold=True,
                    )
                    for dk in (1.0, 3.0)
                    for dy in (0.8, -2.5, 4.0)
                ]
            )
    labels = place_labels(cands, scale, rtexts)
    d.add(*items, *rtexts, *labels)
    place(page, d, lay.field, scale)
    soft = [
        f"Лист 22: подписи «{a.text}» и «{b.text}» налезают"
        for a, b in overlaps(rtexts + labels, scale)
    ]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    tri: list[Item] = [Poly([(300, 60), (200, 240), (400, 240)], "elev_marker")]
    y = _legend(page, x0, y, w, [(tri, "направление взгляда; Р3/25: развёртка 3 на листе 25")])
    names = {r.id: r.name for r in ctx.model.rooms}
    rows = [
        [
            e.number,
            names.get(e.room_id, e.room_id),
            str(wall_number(plans[e.room_id], e.side)),
            e.sheet,
        ]  # type: ignore[arg-type]
        for e in ctx.design.elevations
        if e.room_id in plans
    ]
    cols = [("№", 12 * mm), ("Помещение", w - 50 * mm), ("Стена", 18 * mm), ("Лист", 20 * mm)]
    y, fits = table(page, x0, y, cols, rows, row_h=4.6 * mm, size=6.5)
    if not fits:
        soft.append("Лист 22: перечень развёрток не помещается")
    notes = [
        "1. Стены помещения нумеруются по часовой стрелке от двери.",
        "2. Кухня и санузлы развёрнуты целиком, в комнатах стены с розетками, ТВ, шкафами и акцентом.",
    ]
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


# ── лист 30 ──────────────────────────────────────────────────────────────────


def summary_rows(ctx: Context) -> list[list[str]]:
    """Сводная ведомость: раздел, материал, помещения, количество, с запасом."""
    reserve = 1 + float(rule("finish", "floor.reserve")) / 100
    names = {r.id: r.name for r in ctx.model.rooms}
    out: list[list[str]] = [["Полы", "", "", "", ""]]
    rows, _ = floor_rows(ctx)
    out += [["", r[0], r[1], f"{r[2]} м²", f"{r[3]} м²"] for r in rows]
    out.append(["Стены", "", "", "", ""])
    wrows, _ = wall_rows(ctx)
    for code, mat, rooms, area in wrows:
        a = float(area.replace(",", "."))
        tile = any(
            w.code == code and w.zone in ("tile", "backsplash") for w in ctx.design.walls_finish
        )
        extra = f"{_fmt(a * reserve, 1)} м²" if tile else f"{area} м²"
        out.append([code, mat, rooms, f"{area} м²", extra])
    out.append(["Потолки", "", "", "", ""])
    by_type: dict[str, list] = {}
    for c in ctx.design.ceilings:
        by_type.setdefault(c.type, []).append(c)
    for t, cs in by_type.items():
        a = sum(c.area_m2 for c in cs)
        rooms = ", ".join(names.get(c.room_id, c.room_id) for c in cs)
        out.append(["", CEILING_NAMES[t], rooms, f"{_fmt(a)} м²", f"{_fmt(a)} м²"])
    srows, total = skirting_rows(ctx)
    if total:
        out.append(["Плинтус", "", "", "", ""])
        kinds: dict[str, list[list[str]]] = {}
        for r in srows:
            kinds.setdefault(r[1], []).append(r)
        for kind, rs in kinds.items():
            m = sum(float(r[2].replace(",", ".")) for r in rs)
            out.append(
                [
                    "",
                    kind,
                    ", ".join(r[0] for r in rs),
                    f"{_fmt(m, 1)} м",
                    f"{_fmt(m * reserve, 1)} м",
                ]
            )
    if ctx.design.warm_floors:
        a = sum(wf.area_m2 for wf in ctx.design.warm_floors)
        rooms = ", ".join(dict.fromkeys(names.get(wf.room_id, "") for wf in ctx.design.warm_floors))
        out += [
            ["Тёплый пол", "", "", "", ""],
            ["", "нагревательный мат", rooms, f"{_fmt(a)} м²", f"{_fmt(a)} м²"],
        ]
    return out


def render_summary(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    mm = PT_PER_MM
    f = lay.field
    x0, y = f.x0 + 4 * mm, f.y0 + 4 * mm
    w = f.width - 8 * mm
    cols = [("Раздел", 24 * mm), ("Материал", 80 * mm), ("Помещения", w - 160 * mm), ("Количество", 28 * mm),
            ("С запасом", 28 * mm)]  # fmt: skip
    rows = summary_rows(ctx)
    y, fits = table(page, x0, y, cols, rows, row_h=5.5 * mm, size=7.5)
    soft = [] if fits else ["Лист 30: сводная ведомость не помещается"]
    x0, w, y = _side(lay.side)
    notes = [
        "1. Количество по чертежам без запаса; запас 10% на подрезку плитки, покрытий пола и плинтуса.",
        "2. Краска считается по площади стен; расход на слой по паспорту краски.",
        "3. Мебель, свет и сантехника в ведомости листа 29.",
    ]
    side_text(page, x0, y, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft
