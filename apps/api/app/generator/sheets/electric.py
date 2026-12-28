"""Листы 17-19: план освещения, выключатели с группами включения, розетки и электровыводы.

Подложка: стены и проёмы как на листе 6, мебель серой тонкой линией. Знаки из plan/electric.py.
"""

from collections import Counter
from collections.abc import Callable, Collection, Sequence
from math import hypot

import pymupdf
from shapely.geometry import LineString
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel
from app.generator import finish
from app.generator.analyze import RoomPlan, analyze
from app.generator.context import Context
from app.generator.design import Light
from app.generator.drawing.board import COVERED, Board
from app.generator.drawing.layout import text_box
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Item, Line, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table
from app.generator.geom import Rect, Side, side_length, side_point, world_to_local
from app.generator.plan.draw import base_board, base_drawing
from app.generator.plan.electric import (
    INWARD,
    Mount,
    label_spots,
    light_items,
    link,
    mount,
    socket_items,
    socket_label,
    switch_items,
    switch_point,
    underlay,
)
from app.generator.plan.measure import room_inner
from app.generator.rules import rule
from app.generator.sheets.furniture import side_text
from app.generator.sheets.furniture_dims import _dim
from app.generator.sheets.zones import renamed
from app.generator.workzone import outline

# ряды размерных линий от стены, мм на бумаге
DIM_ROWS = (3.0, 6.5, 10.0, 13.5, 17.0, 20.5, 24.0, 27.5)
SAME_POINT = 20  # мм вдоль стены: знаки на одной вертикали
LIGHTING = "План освещения"
SWITCHES = "План выключателей с группами"
SOCKETS = "План розеток и электровыводов"
KIND_NAMES = {
    "ceiling": "люстра или потолочный светильник",
    "spot": "точечный светильник",
    "pendant": "подвесной светильник",
    "track": "трековая система",
    "wall": "бра, настенный светильник",
    "led_strip": "светодиодная лента",
    "floor": "торшер",
}
SCENE_NAMES = {"general": "общий", "work": "рабочий", "local": "локальный", "evening": "вечерний"}


def _base(ctx: Context, scale: int) -> Drawing:
    d = base_drawing(ctx.model, scale)
    d.add(*underlay(ctx.design.furniture))
    return d


def strip_span(ctx: Context, plan: RoomPlan, x: Light) -> tuple[Side, int, int] | None:
    """Столешница, над которой висит лента: стена и участок вдоль неё."""
    q = Rect(x.position.x, x.position.y, x.position.x + 1, x.position.y + 1)
    side = min(plan.wall_ids, key=lambda s: world_to_local(plan.rect, s, q)[2])
    t = world_to_local(plan.rect, side, q)[0]
    spans = finish.counter_spans(plan, side, ctx.design)
    if not spans:
        return None
    a, b = min(spans, key=lambda ab: (max(ab[0] - t, t - ab[1], 0), ab[0] - ab[1]))
    return side, a, b


def light_marks(ctx: Context, plan: RoomPlan, x: Light, scale: int) -> list[Item]:
    """Знак светильника; лента по длине столешницы, а не условным отрезком."""
    span = strip_span(ctx, plan, x) if x.kind == "led_strip" else None
    if span is None:
        return light_items(x, plan.rect, scale)
    side, a, b = span
    n = INWARD[side]
    ends = [side_point(plan.rect, side, t) for t in (a, b)]
    off = 0.8 * scale
    p, q = ((round(e[0] + n[0] * off), round(e[1] + n[1] * off)) for e in ends)
    return [Line(p, q, "el_led")]


def _aim(x: Light, items: list[Item]) -> tuple[int, int]:
    if x.kind == "led_strip" and isinstance(items[0], Line):
        a, b = items[0].a, items[0].b
        return (a[0] + b[0]) // 2, (a[1] + b[1]) // 2
    return x.position.x, x.position.y


def electric_board(ctx: Context, scale: int) -> Board:
    """Доска листов 12-19: стены и оборудование закрывать нельзя, мебель на подложке можно."""
    board = base_board(ctx.model, scale)
    board.cross(underlay(ctx.design.furniture), 0.3)
    return board


def put_labels(board: Board, cands: list[list[Text]], ctx: Context) -> None:
    """Подписи знаков внутри помещений: сначала те, у кого меньше свободных мест."""
    inner = unary_union([outline(room_inner(ctx.model, r)) for r in ctx.model.rooms])

    def tight(cs: list[Text]) -> int:
        return sum(board.cost(c, inner) < COVERED for c in cs)

    for cs in sorted(cands, key=tight):
        board.put(cs, inner)


def _legend(
    page: pymupdf.Page, x0: float, y: float, w: float, rows: list[tuple[list[Item], str]]
) -> float:
    mm = PT_PER_MM
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Условные обозначения", 9.5, bold=True)
    y += 8 * mm
    for items, label in rows:
        place(page, Drawing(list(items)), pymupdf.Rect(x0, y, x0 + 12 * mm, y + 6 * mm), 50)
        fit_text(page, pymupdf.Rect(x0 + 14 * mm, y + 0.5 * mm, x0 + w, y + 6 * mm), label, 7.5)
        y += 6.5 * mm
    return y + 3 * mm


def _sample_mount() -> Mount:
    return Mount("N", 0, (0, 0), INWARD["N"], (1, 0))


def _side(lay: pymupdf.Rect) -> tuple[float, float, float]:
    mm = PT_PER_MM
    return lay.x0 + 3 * mm, lay.width - 6 * mm, lay.y0 + 3 * mm


# ── лист 17 ──────────────────────────────────────────────────────────────────


def render_lighting(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    el = ctx.design.electric
    for x in el.lights:
        if x.room_id in plans:
            d.add(*light_marks(ctx, plans[x.room_id], x, scale))
    place(page, d, lay.field, scale)
    lighting_side(page, lay.side, ctx)
    return []


def _light_sample(kind: str) -> list[Item]:
    from app.generator.design import Light, Point
    from app.generator.geom import Rect

    x = Light(id="x", room_id="x", kind=kind, position=Point(x=300, y=150))  # type: ignore[arg-type]
    return light_items(x, Rect(0, 100, 600, 400), 50)


def lighting_side(page: pymupdf.Page, lay: pymupdf.Rect, ctx: Context) -> None:
    mm = PT_PER_MM
    x0, w, y = _side(lay)
    el = ctx.design.electric
    kinds = [k for k in KIND_NAMES if any(x.kind == k for x in el.lights)]
    y = _legend(page, x0, y, w, [(_light_sample(k), KIND_NAMES[k]) for k in kinds])
    names = {r.id: r.name for r in renamed(ctx).rooms}
    rows = []
    for rid in dict.fromkeys(x.room_id for x in el.lights):
        mine = [x for x in el.lights if x.room_id == rid]
        scenes = ", ".join(SCENE_NAMES[s] for s in dict.fromkeys(x.scenario for x in mine))
        temps = "/".join(str(t) for t in sorted({x.cct_k for x in mine}))
        rows.append([names.get(rid, rid), str(len(mine)), scenes, temps])
    cols = [("Помещение", w - 62 * mm), ("Шт.", 10 * mm), ("Сценарии", 34 * mm), ("K", 18 * mm)]
    y, _ = table(page, x0, y, cols, rows, row_h=5 * mm, size=7)
    notes = [
        "1. Положение светильников условное, уточнить по плану потолков.",
        "2. Цветовая температура по анкете: тёплый свет для отдыха, нейтральный для работы.",
        "3. Лента идёт под верхними шкафами по всей столешнице, вывод питания на h"
        f" {rule('electric', 'light.counter_strip_h')}.",
    ]
    side_text(page, x0, y + 6 * mm, w, lay.y1 - 2 * mm, "Примечание", notes)


# ── лист 18 ──────────────────────────────────────────────────────────────────


def switches_plate(ctx: Context, scale: int) -> tuple[Drawing, Board]:
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    board = electric_board(ctx, scale)
    el = ctx.design.electric
    aims: dict[str, tuple[int, int]] = {}  # куда ведёт дуга группы: на сам знак
    for x in el.lights:
        if x.room_id in plans:
            its = light_marks(ctx, plans[x.room_id], x, scale)
            aims[x.id] = _aim(x, its)
            d.add(*its)
            board.block(its)
    cands: list[list[Text]] = []
    links: list[Item] = []
    for i, sw in enumerate(el.switches):
        plan = plans.get(sw.room_id)
        mt = mount(ctx.model, plan, sw.wall_id, sw.offset) if plan else None
        if mt is None:
            continue
        its = switch_items(sw, mt, scale)
        d.add(*its)
        board.block(its)
        board.cross(its, 3.0)
        p = switch_point(mt, scale)
        style = f"link_{i % 6}"
        for lid in sw.controls:
            if lid in aims and sw.kind != "master":
                links.append(link(p, aims[lid], style))
        if sw.h != 900:
            cands.append(label_spots(mt, f"h{sw.h}", scale, depth=6))
    d.add(*links)
    board.cross(links)
    put_labels(board, cands, ctx)
    d.add(*board.texts)
    return d, board


def render_switches(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    el = ctx.design.electric
    d, board = switches_plate(ctx, scale)
    place(page, d, lay.field, scale)
    soft = [f"Лист 18: {p}" for p in board.problems()]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    sm = _sample_mount()
    from app.generator.design import Switch

    def sample(kind: str, keys: int) -> list[Item]:
        s = Switch(id="x", room_id="x", wall_id="x", offset=0, keys=keys, kind=kind)  # type: ignore[arg-type]
        return switch_items(s, sm, 50)

    rows: list[tuple[list[Item], str]] = [
        (sample("single", 1), "выключатель одноклавишный, h 900"),
        (sample("single", 2), "выключатель двухклавишный"),
        (sample("pass", 1), "проходной выключатель"),
        (sample("master", 1), "мастер-выключатель «выключить всё»"),
        ([link((0, 150), (600, 150), "link_0", 0.3)], "группа включения: выключатель и его свет"),
    ]
    present = {(s.kind, s.keys) for s in el.switches}
    rows = [r for r in rows if r[1].startswith("группа") or _present(r[1], present)]
    y = _legend(page, x0, y, w, rows)
    counts = Counter(s.kind for s in el.switches)
    notes = [
        "1. Выключатели h 900 от чистого пола, у кровати h 700, со стороны ручки двери,"
        " не ближе 100 мм к наличнику.",
        "2. Санузел: выключатель снаружи у двери; если внутри, то IP44 и дальше 600 мм от воды.",
        f"3. Всего: одиночных {counts['single']}, проходных {counts['pass']},"
        f" мастер {counts['master']}.",
    ]
    side_text(page, x0, y, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


def _present(label: str, present: Collection[tuple[str, int]]) -> bool:
    kinds = {k for k, _ in present}
    if label.startswith("проходной"):
        return "pass" in kinds
    if label.startswith("мастер"):
        return "master" in kinds
    if label.startswith("выключатель двух"):
        return any(n == 2 for _, n in present)
    return True


# ── лист 19 ──────────────────────────────────────────────────────────────────


def sockets_plate(ctx: Context, scale: int) -> tuple[Drawing, Board]:
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    board = electric_board(ctx, scale)
    el = ctx.design.electric
    cands: list[list[Text]] = []
    dims: list[tuple[Mount, tuple[int, int]]] = []
    for s in el.sockets:
        plan = plans.get(s.room_id)
        mt = mount(ctx.model, plan, s.wall_id, s.offset) if plan else None
        if plan is None or mt is None:
            continue
        its = socket_items(s, mt, scale)
        d.add(*its)
        board.block(its)
        board.cross(its, 3.0)
        cands.append(label_spots(mt, socket_label(s), scale))
        dims += corner_of(plan, mt)
    put_labels(board, cands, ctx)
    d.add(*corner_dims(dims, board, ctx.model))
    d.add(*board.texts)
    return d, board


def render_sockets(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    el = ctx.design.electric
    d, board = sockets_plate(ctx, scale)
    place(page, d, lay.field, scale)
    soft = [f"Лист 19: {p}" for p in board.problems()]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    sm = _sample_mount()
    from app.generator.design import Socket

    def sample(purpose: str, ip: str = "IP20") -> list[Item]:
        s = Socket(id="x", room_id="x", wall_id="x", offset=0, h=300, purpose=purpose, ip=ip)  # type: ignore[arg-type]
        return socket_items(s, sm, 50)

    rows: list[tuple[list[Item], str]] = [
        (sample("general"), "розетка 220 В, «2×» сдвоенная"),
        (sample("general", "IP44"), "розетка влагозащищённая IP44"),
        (sample("lan"), "интернет (LAN) или ТВ"),
        (sample("ac"), "электровывод с подписью назначения"),
    ]
    y = _legend(page, x0, y, w, rows)
    groups = {g.id: g for g in el.groups}
    rcd = sorted({g.title for g in groups.values() if g.rcd_ma})
    notes = [
        "1. h: высота от чистого пола до центра блока, мм.",
        "2. Привязки от угла по черновой стене до центра блока, мм.",
        "3. Розетки в санузле IP44, не ближе 600 мм к ванне, душу и раковине.",
        "4. С УЗО 30 мА: " + "; ".join(rcd) + "." if rcd else "4. Группы УЗО по ведомости.",
        "5. Сечения и номиналы автоматов подбирает электрик.",
    ]
    side_text(page, x0, y, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


def corner_of(plan: RoomPlan, mt: Mount) -> list[tuple[Mount, tuple[int, int]]]:
    """Привязка к ближайшему углу вдоль стены; у самого угла (до 150 мм) не нужна."""
    L = side_length(plan.rect, mt.side)
    corner_t = 0 if mt.t <= L - mt.t else L
    if abs(mt.t - corner_t) < 150:
        return []
    return [(mt, side_point(plan.rect, mt.side, corner_t))]


def _above(t: Text, on: tuple[int, int], scale: int) -> bool:
    """Число над своей линией, а у вертикальной слева от неё: в соседних рядах не перепутать."""
    x, y = text_box(t, scale).centroid.coords[0]
    return x < on[0] if t.angle else y < on[1]


def corner_dims(
    dims: list[tuple[Mount, tuple[int, int]]], board: Board, m: ApartmentModel
) -> list[Item]:
    """Размерные линии от угла до знака. Каждая в своём ряду от стены: линии одного угла не
    ложатся друг на друга, а число не закрывает знаки, стены и подписи. Короткие ближе к стене."""
    scale = board.scale
    out: list[Item] = []
    busy: list[LineString] = []
    inner = unary_union([outline(room_inner(m, r)) for r in m.rooms])
    seen: set[tuple[tuple[int, int], int, int]] = set()
    order = sorted(dims, key=lambda d: (hypot(d[0].at[0] - d[1][0], d[0].at[1] - d[1][1]), d[0].at))
    for mt, corner in order:
        near = (mt.t // SAME_POINT, (mt.t + SAME_POINT // 2) // SAME_POINT)
        if {(corner, i, n) for i, n in enumerate(near)} & seen:
            continue  # розетка и вывод друг над другом: привязка одна
        seen |= {(corner, i, n) for i, n in enumerate(near)}
        best: tuple[float, list[Item], Text, LineString] | None = None
        for i, row in enumerate(DIM_ROWS):
            off = row * scale
            a = (round(corner[0] + mt.n[0] * off), round(corner[1] + mt.n[1] * off))
            b = (round(mt.at[0] + mt.n[0] * off), round(mt.at[1] + mt.n[1] * off))
            line = LineString([a, b])
            cost = 1.5 * i + 20.0 * sum(line.distance(x) < scale for x in busy)
            cost += 3.0 * sum(line.intersects(text_box(t, scale)) for t in board.texts)
            if best is not None and cost >= best[0]:
                continue
            its, ts = _dim(a, b, scale, spots=True)
            ts = [t for t in ts if _above(t, a, scale)]
            t = ts[board.best(ts, inner)]
            cost += board.cost(t, inner)
            if best is None or cost < best[0]:
                ext = Line(mt.at, (b[0] + mt.n[0] * scale, b[1] + mt.n[1] * scale), "dim")
                best = (cost, [*its, ext], t, line)
        assert best is not None
        out += best[1]
        busy.append(best[3])
        board.cross(best[1])
        board.hold([best[2]])
    return out


def place_padded(
    cands: list[list[Text]],
    scale: int,
    pad_mm: float = 0.8,
    avoid: Sequence[BaseGeometry] = (),
    inside: Sequence[BaseGeometry | None] = (),
) -> list[Text]:
    """Как place_labels, но подписи держат зазор pad_mm: вплотную они читаются слитно.
    avoid: знаки, на которые подписи не ложатся; inside[i]: где должна стоять i-я подпись."""
    pad = pad_mm * scale
    boxes: list = [a.buffer(pad / 2) for a in avoid]
    out: list[Text] = []
    for i, cs in enumerate(cands):
        area = inside[i] if i < len(inside) else None
        if area is not None:
            cs = [c for c in cs if area.contains(text_box(c, scale))] or cs
        choice = cs[0]
        for c in cs:
            b = text_box(c, scale).buffer(pad)
            if not any(b.intersects(x) for x in boxes):
                choice = c
                break
        out.append(choice)
        boxes.append(text_box(choice, scale).buffer(pad))
    return out


RENDER: dict[str, tuple[str, Callable[..., list[str]]]] = {
    "17": (LIGHTING, render_lighting),
    "18": (SWITCHES, render_switches),
    "19": (SOCKETS, render_sockets),
}
