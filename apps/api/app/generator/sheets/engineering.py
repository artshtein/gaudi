"""Листы 12-13: сантехника с привязкой выводов, тёплый пол (план G4, задача 4).

Подложка как у листов электрики: стены, проёмы, мебель серой линией.
"""

from collections.abc import Callable

import pymupdf
from shapely.geometry import Polygon

from app.generator.analyze import analyze
from app.generator.context import Context
from app.generator.design import Outlet, Plumbing, Point
from app.generator.drawing.board import Board
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Item, Poly, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import table
from app.generator.plan.electric import label_spots, mount, socket_items, socket_label
from app.generator.plan.engineering import plumbing_items, plumbing_label
from app.generator.plumbing import NAMES
from app.generator.sheets.electric import (
    _base,
    _legend,
    _sample_mount,
    _side,
    corner_dims,
    corner_of,
    electric_board,
    put_labels,
)
from app.generator.sheets.furniture import side_text
from app.generator.sheets.zones import renamed

PLUMBING = "План сантехники с привязкой выпусков"
WARM = "План тёплого пола"


def _fmt(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


# ── лист 12 ──────────────────────────────────────────────────────────────────


def plumbing_rows(ctx: Context) -> list[list[str]]:
    names = {r.id: r.name for r in renamed(ctx).rooms}
    rows = []
    for p in ctx.design.plumbing:
        water = [o for o in p.outlets if o.kind != "sewer"]
        sewer = [o for o in p.outlets if o.kind == "sewer"]
        w = (
            ", ".join(f"{'Х' if o.kind == 'cold' else 'Г'} h{o.h}" for o in water)
            if water
            else "от мойки"
        )
        s = ", ".join(f"Ø{o.d_mm} h{o.h}" for o in sewer) or "нет"
        rows.append([names.get(p.room_id, p.room_id), NAMES.get(p.fixture, p.fixture), w, s])
    return rows


def plumbing_plate(ctx: Context, scale: int) -> tuple[Drawing, Board]:
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    board = electric_board(ctx, scale)
    cands: list[list[Text]] = []
    dims = []
    for p in ctx.design.plumbing:
        plan = plans.get(p.room_id)
        mt = mount(ctx.model, plan, p.wall_id, p.offset) if plan and p.wall_id else None
        if plan is None or mt is None:
            continue
        its = plumbing_items(p, mt, scale)
        d.add(*its)
        board.block(its)
        cands.append(label_spots(mt, plumbing_label(p), scale, depth=6.5))
        if p.outlets:
            dims += corner_of(plan, mt)
    # стояки, к которым подключены выводы
    fixed = {f.id: f for f in ctx.model.fixed}
    for rid in dict.fromkeys(p.riser_id for p in ctx.design.plumbing if p.riser_id):
        f = fixed[rid]
        rx, ry = f.position.x, f.position.y
        k = scale
        cands.append(
            [
                Text(
                    (round(rx + dx * k), round(ry + dy * k)),
                    "Ст.К",
                    1.8,
                    anchor="middle",
                    halo=True,
                )
                for dx, dy in ((0, -4), (0, 5), (-6, 0.6), (6, 0.6), (0, -7), (0, 8), (-9, 0.6),
                               (9, 0.6))
            ]
        )  # fmt: skip
    put_labels(board, cands, ctx)
    d.add(*corner_dims(dims, board, ctx.model))
    d.add(*board.texts)
    return d, board


def render_plumbing(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    d, board = plumbing_plate(ctx, scale)
    place(page, d, lay.field, scale)
    soft = [f"Лист 12: {p}" for p in board.problems()]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    sm = _sample_mount()

    def sample(*outs: Outlet) -> list[Item]:
        p = Plumbing(
            id="x", fixture="sink", position=Point(x=0, y=0), outlet_h=0, outlets=list(outs)
        )
        return plumbing_items(p, sm, 50)

    y = _legend(
        page,
        x0,
        y,
        w,
        [
            (sample(Outlet(kind="cold", h=0)), "холодная вода (Х)"),
            (sample(Outlet(kind="hot", h=0)), "горячая вода (Г)"),
            (sample(Outlet(kind="sewer", h=0, d_mm=50)), "канализация (К), диаметр, мм"),
            (sample(), "подключение под мойкой"),
        ],
    )
    cols = [("Помещение", 24 * mm), ("Прибор", 28 * mm), ("Вода", 25 * mm), ("К", w - 77 * mm)]
    y, fits = table(page, x0, y, cols, plumbing_rows(ctx), row_h=4.6 * mm, size=6.5)
    if not fits:
        soft.append("Лист 12: таблица выводов не помещается")
    notes = [
        "1. h: высота оси вывода от чистого пола, мм.",
        "2. Привязки от угла по черновой стене до оси вывода, мм.",
        "3. Расстояние между выводами Х и Г 150 мм.",
        "4. Трассы и уклоны канализации определяет сантехник по месту.",
    ]
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


# ── лист 13 ──────────────────────────────────────────────────────────────────


def warm_plate(ctx: Context, scale: int) -> tuple[Drawing, Board]:
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    board = electric_board(ctx, scale)
    warm = ctx.design.warm_floors
    socks = {s.id: s for s in ctx.design.electric.sockets}
    cands: list[list[Text]] = []
    for sid in dict.fromkeys(wf.thermostat_socket_id for wf in warm if wf.thermostat_socket_id):
        s = socks[sid]
        plan = plans.get(s.room_id)
        mt = mount(ctx.model, plan, s.wall_id, s.offset) if plan else None
        if mt is None:
            continue
        its = socket_items(s, mt, scale)
        d.add(*its)
        board.block(its)
        cands.append(label_spots(mt, socket_label(s), scale))
    for wf in warm:
        pts = [(p.x, p.y) for p in wf.polygon]
        d.items.insert(0, Poly(pts, "warm"))
        poly = Polygon(pts)
        c = poly.representative_point()
        board.put(
            [
                Text(
                    (round(c.x + dx * scale), round(c.y + dy * scale)),
                    f"ТП {_fmt(wf.area_m2)} м²",
                    2.0,
                    anchor="middle",
                )
                for dx, dy in ((0, 0), (0, 4), (0, -4), (5, 0), (-5, 0), (0, 8), (0, -8))
            ],
            poly,
        )
    put_labels(board, cands, ctx)
    d.add(*board.texts)
    return d, board


def render_warm(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    warm = ctx.design.warm_floors
    d, board = warm_plate(ctx, scale)
    place(page, d, lay.field, scale)
    soft = [f"Лист 13: {p}" for p in board.problems()]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    swatch: list[Item] = [Poly([(0, 60), (600, 60), (600, 240), (0, 240)], "warm")]
    from app.generator.design import Socket

    thermo = Socket(id="x", room_id="x", wall_id="x", offset=0, h=900, purpose="thermostat")
    y = _legend(
        page,
        x0,
        y,
        w,
        [
            (swatch, "зона укладки нагревательного мата"),
            (socket_items(thermo, _sample_mount(), 50), "терморегулятор, h 900"),
        ],
    )
    names = {r.id: r.name for r in renamed(ctx).rooms}
    if warm:
        by_room: dict[str, float] = {}
        for wf in warm:
            by_room[wf.room_id] = by_room.get(wf.room_id, 0) + wf.area_m2
        rows = [[names.get(r, r), _fmt(a)] for r, a in by_room.items()]
        rows.append(["Итого", _fmt(sum(by_room.values()))])
        y, _ = table(page, x0, y, [("Помещение", w - 25 * mm), ("м²", 25 * mm)], rows, 5 * mm, 7)
        notes = [
            "1. Электрический тёплый пол: нагревательный мат в клей под плитку или в стяжку.",
            "2. Мат не кладётся под ванну, душ, унитаз, тумбы и шкафы.",
            "3. Датчик температуры пола в гофре между витками, выход к терморегулятору.",
            "4. Каждая зона своей группой щита с УЗО 30 мА.",
        ]
    else:
        notes = ["Тёплый пол анкетой не предусмотрен."]
    side_text(page, x0, y + 4 * mm, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


RENDER: dict[str, tuple[str, Callable[..., list[str]]]] = {
    "12": (PLUMBING, render_plumbing),
    "13": (WARM, render_warm),
}
