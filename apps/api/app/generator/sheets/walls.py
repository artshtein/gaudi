"""Листы 21, 22, 30: план отделки стен с ведомостью, схема развёрток, сводная ведомость материалов
(план G5, задача 4)."""

import pymupdf
from shapely.geometry import Polygon

from app.generator.analyze import RoomPlan, analyze
from app.generator.context import Context
from app.generator.design import WallFinish
from app.generator.drawing.board import ORDER, Board
from app.generator.drawing.layout import text_box
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Anchor, Drawing, Item, Line, Poly, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import table
from app.generator.elevations import CHAIN_GAP, face_of, wall_number
from app.generator.faces import Face
from app.generator.finish import NO_FLOOR
from app.generator.plan.draw import base_board, base_drawing, room_labels
from app.generator.plan.elevation import code_style
from app.generator.rules import rule
from app.generator.sheets.electric import _legend, _side
from app.generator.sheets.elevation import code_label
from app.generator.sheets.furniture import side_text
from app.generator.sheets.surfaces import CEILING_NAMES, floor_rows, skirting_rows
from app.generator.sheets.zones import renamed
from app.generator.walls import cut

WALLS = "План отделки стен с ведомостью"
SCHEME = "Схема развёрток"
SUMMARY = "Сводная ведомость материалов"


def _fmt(x: float, n: int = 2) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def wall_rows(ctx: Context) -> tuple[list[list[str]], float]:
    """Ведомость отделки стен по кодам: код, материал и цвет, помещения, м². Второе: итог."""
    names = {r.id: r.name for r in renamed(ctx).rooms}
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


def _solid_runs(face: Face, a: int, b: int) -> list[tuple[int, int]]:
    """Участки a..b вдоль стены без дверных проёмов: в проёме отделывать нечего."""
    runs = [(a, b)]
    for g in face.gaps:
        if g.kind in ("door", "arch", "balcony_door"):
            runs = cut(runs, g.t0, g.t1)
    return runs


def walls_plate(ctx: Context, scale: int) -> tuple[Drawing, Board]:
    plans = analyze(ctx.model)
    d = base_drawing(ctx.model, scale)
    board = base_board(ctx.model, scale)
    k = scale
    cands: list[list[Text]] = []

    def splashes(plan: RoomPlan, face: Face) -> list[tuple[int, int]]:
        return [
            (x.a - face.base, x.b - face.base)
            for x in ctx.design.walls_finish
            if x.room_id == plan.room.id
            and x.zone == "backsplash"
            and plan.face_with(x.wall_id, x.a) == face
        ]

    for wf in ctx.design.walls_finish:
        plan = plans.get(wf.room_id)
        face = plan.face_with(wf.wall_id, wf.a) if plan else None
        if face is None:
            continue
        splash = wf.zone == "backsplash"
        off = round((1.6 if splash else 0.6) * k)
        runs = _solid_runs(face, wf.a - face.base, wf.b - face.base)
        for t0, t1 in runs:
            d.add(Line(face.point(t0, off), face.point(t1, off), code_style(wf.code, line=True)))
        if wf.zone not in ("main", "tile", "accent", "backsplash") or not runs:
            continue
        if face.length < CHAIN_GAP * k:  # к узкому выступу код не встанет, он как у соседей
            continue
        t0, t1 = max(runs, key=lambda r: r[1] - r[0])
        n = face.n
        # в комнате сложной формы код стены ставим мимо линии фартука, если там есть место
        covered = [] if splash or plan is None or plan.is_rect else splashes(plan, face)
        cands.append(
            [
                Text(
                    (round(p[0] + n[0] * dep * k), round(p[1] + n[1] * dep * k + 0.6 * k)),
                    wf.code,
                    1.8,
                    anchor="middle",
                )
                for dep in ((5.5, 7.5, 9.5) if splash else (3.5, 5.5, 7.5))
                for part in sorted(
                    (0.5, 0.33, 0.67, 0.15, 0.85),
                    key=lambda part: any(x <= t0 + (t1 - t0) * part <= y for x, y in covered),
                )
                for p in [face.point(round(t0 + (t1 - t0) * part))]
            ]
        )
    items, _ = room_labels(renamed(ctx), scale, board=board)
    for cs in cands:
        board.put(cs)
    d.add(*items, *board.texts)
    return d, board


def render_walls(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    d, board = walls_plate(ctx, scale)
    place(page, d, lay.field, scale)
    soft = [f"Лист 21: {p}" for p in board.problems()]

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


def scheme_plate(ctx: Context, scale: int) -> tuple[Drawing, Board]:
    """Знаки взгляда у середины каждой развёрнутой стены и подписи к ним: свои рядом со знаком,
    чужие знаки, стены и названия помещений не закрывают."""
    plans = analyze(ctx.model)
    d = base_drawing(ctx.model, scale)
    board = base_board(ctx.model, scale)
    k = scale
    cands: list[list[Text]] = []
    for e in ctx.design.elevations:
        plan = plans.get(e.room_id)
        if plan is None:
            continue
        face = face_of(plan, e)
        mid = face.length // 2
        marker = Poly(
            [
                face.point(mid, 2 * k),
                face.point(mid + 1.6 * k, 5 * k),
                face.point(mid - 1.6 * k, 5 * k),
            ],
            "elev_marker",
        )
        d.add(marker)
        board.block([marker])
        n, (x, y) = face.n, face.point(mid, 5 * k)
        label = f"{e.number}/{e.sheet}"

        def text(
            dx: float, dy: float, anchor: Anchor, label: str = label, x: int = x, y: int = y
        ) -> Text:
            return Text(
                (round(x + dx * k), round(y + dy * k)), label, 2.2, anchor=anchor, bold=True
            )

        ends: tuple[tuple[float, Anchor], ...] = ((2.4, "start"), (-2.4, "end"))
        if face.side in ("N", "S"):  # подпись под или над знаком, по центру, иначе сбоку от него
            low = 2.1 if n[1] > 0 else -0.6
            cands.append(
                [text(0, n[1] * dk + low, "middle") for dk in (1.5, 3.5, 5.5)]
                + [text(dx, n[1] * dy + 0.8, a) for dy in (-1.5, 1.0) for dx, a in ends]
            )
        else:  # сбоку от знака, от него в глубь помещения, иначе над или под ним
            anchor: Anchor = "start" if n[0] > 0 else "end"
            cands.append(
                [text(n[0] * dk, dy, anchor) for dk in (1.0, 3.0) for dy in (0.8, -2.5, 4.0)]
                + [text(-n[0] * 1.5, dy, "middle") for dy in (-2.2, 3.9)]
            )
    items, _ = room_labels(renamed(ctx), scale, board=board)

    # сначала подписи, у которых меньше свободных мест: в тесном санузле им достаётся своё
    def free(cs: list[Text]) -> int:
        return sum(board.cost(t) < 1 for t in cs)

    held: list[Polygon] = []
    for cs in sorted(cands, key=free):
        boxes = [text_box(t, k) for t in cs]
        # строка вплотную к чужой подписи читается слитно: лучше следующее место
        tight = [any(b.distance(o) < k for o in held) for b in boxes]
        i = board.best(cs, extra=lambda i, tight=tight: ORDER * i + 3 * tight[i])  # type: ignore[misc]
        board.hold([cs[i]])
        held.append(boxes[i])
    d.add(*items, *board.texts)
    return d, board


def render_scheme(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d, board = scheme_plate(ctx, scale)
    place(page, d, lay.field, scale)
    soft = [f"Лист 22: {p}" for p in board.problems()]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    tri: list[Item] = [Poly([(300, 60), (200, 240), (400, 240)], "elev_marker")]
    y = _legend(page, x0, y, w, [(tri, "направление взгляда; Р3/25: развёртка 3 на листе 25")])
    names = {r.id: r.name for r in renamed(ctx).rooms}
    rows = [
        [
            e.number,
            names.get(e.room_id, e.room_id),
            str(wall_number(plans[e.room_id], face_of(plans[e.room_id], e))),
            e.sheet,
        ]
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
    if any(not p.is_rect and p.room.type not in NO_FLOOR for p in plans.values()):
        notes.append("3. Помещения сложной формы развёрнуты по всем стенам, кроме узких выступов.")
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


# ── лист 30 ──────────────────────────────────────────────────────────────────


def summary_rows(ctx: Context) -> list[list[str]]:
    """Сводная ведомость: раздел, материал, помещения, количество, с запасом."""
    reserve = 1 + float(rule("finish", "floor.reserve")) / 100
    names = {r.id: r.name for r in renamed(ctx).rooms}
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
