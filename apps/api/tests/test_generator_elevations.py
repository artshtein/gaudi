"""Развёртки: выбор стен, вид стены, раскладка по листам 23-28 (план G5, задача 3)."""

import pytest

from app.generator import elevations
from app.generator.sockets import BATH_ROOMS
from tests.test_generator_finish import built
from tests.test_generator_sockets import SLUGS

FIELD = (285.0, 235.0)


@pytest.mark.parametrize("slug", SLUGS)
def test_kitchen_and_bath_get_every_wall(slug: str) -> None:
    ctx, plans, _ = built(slug)
    els, _ = elevations.run(ctx.model, plans, ctx.design, FIELD)
    for rid, plan in plans.items():
        if plan.room.type in (*BATH_ROOMS, "kitchen", "kitchen_living") and plan.is_rect:
            got = {e.side for e in els if e.room_id == rid}
            assert got == set(plan.wall_ids), plan.room.name
    sheets = sorted({int(e.sheet) for e in els})
    assert sheets == list(range(23, 23 + len(sheets))) and sheets[-1] <= 28
    assert [e.number for e in els] == [f"Р{i + 1}" for i in range(len(els))]


@pytest.mark.parametrize("slug", SLUGS)
def test_view_marks_inside_wall(slug: str) -> None:
    ctx, plans, _ = built(slug)
    els, _ = elevations.run(ctx.model, plans, ctx.design, FIELD)
    assert els
    for e in els:
        v = elevations.view(ctx.model, plans[e.room_id], e.side, ctx.design)
        for mk in v.marks:
            assert 0 <= mk.x <= v.length and 0 <= mk.h <= v.height, (mk, v.length)
        for b in v.furniture + v.zones + v.openings:
            assert 0 <= b.x0 < b.x1 <= v.length and 0 <= b.y0 < b.y1 <= v.height + 1


def test_empty_bedroom_wall_skipped() -> None:
    ctx, plans, _ = built("demo-2k-54")
    cands = elevations.pick(plans, ctx.design, ctx.model)
    for rid, side, _ in cands:
        if plans[rid].room.type in (*BATH_ROOMS, "kitchen", "kitchen_living"):
            continue
        v = elevations.view(ctx.model, plans[rid], side, ctx.design)
        assert v.marks or v.furniture or any(z.kind != "main" for z in v.zones)


def test_overflow_goes_to_todo_without_sheet_gaps() -> None:
    ctx, plans, _ = built("demo-3k-68")
    els, todo = elevations.run(ctx.model, plans, ctx.design, (160.0, 130.0))
    sheets = sorted({int(e.sheet) for e in els})
    assert sheets == list(range(23, 29))
    assert todo and "не поместились" in todo[0]


@pytest.mark.parametrize(
    ("slug", "family"),
    [
        ("demo-2k-54", "family_2kids_cat"),
        ("demo-3k-68", "family_2kids_cat"),
        ("demo-3k-68", "single_studio"),
        ("demo-3k-68", "big_family_2k"),
    ],
)
def test_real_field_fits_all_walls(slug: str, family: str) -> None:
    """Поле листа 285×235 мм: при узких полях все нужные стены входят в шесть листов."""
    ctx, plans, _ = built(slug, family)
    els, todo = elevations.run(ctx.model, plans, ctx.design, (285.0, 235.0))
    assert todo == []
    assert els


def test_few_walls_get_bigger_scale() -> None:
    """Когда стен мало и листов хватает, развёртки крупнее: 1:25 вместо 1:30."""
    ctx, plans, _ = built("demo-studio-27")
    plans = {rid: p for rid, p in plans.items() if p.room.type in elevations.BATH_ROOMS}
    els, _ = elevations.run(ctx.model, plans, ctx.design, (285.0, 235.0))
    assert els and els[0].scale == 25


def test_door_lines_meet_at_hinge() -> None:
    """Линии открывания сходятся у петель по Opening.swing; смена стороны петель их переносит,
    у раздвижной двери линий нет (ревью G5, п. 9)."""
    from app.generator.drawing.primitives import Line
    from app.generator.plan.elevation import drawing

    ctx, plans, _ = built("demo-2k-54")
    found = 0
    for rid, plan in plans.items():
        for g in plan.gaps:
            if g.kind != "door":
                continue
            o = next(x for x in ctx.model.openings if x.id == g.opening_id)
            if o.swing in ("sliding", "none"):
                continue
            v = elevations.view(ctx.model, plan, g.side, ctx.design)
            door = next(
                b
                for b in v.openings
                if b.kind == "door" and (b.x0, b.x1) == (round(g.t0), round(g.t1))
            )
            flipped = o.model_copy(
                update={
                    "swing": o.swing.replace("left", "R")
                    .replace("right", "left")
                    .replace("R", "right")
                }
            )
            m2 = ctx.model.model_copy(
                update={"openings": [flipped if x.id == o.id else x for x in ctx.model.openings]}
            )
            v2 = elevations.view(m2, plan, g.side, ctx.design)
            door2 = next(
                b
                for b in v2.openings
                if b.kind == "door" and (b.x0, b.x1) == (round(g.t0), round(g.t1))
            )
            assert {door.hinge, door2.hinge} == {door.x0, door.x1}, (rid, o.swing)
            d, *_ = drawing(v, 30, "x")
            mid = (door.hinge, -(door.y0 + door.y1) // 2)
            assert sum(isinstance(ln, Line) and ln.b == mid for ln in d.items) == 2
            sliding = o.model_copy(update={"swing": "sliding"})
            m3 = ctx.model.model_copy(
                update={"openings": [sliding if x.id == o.id else x for x in ctx.model.openings]}
            )
            v3 = elevations.view(m3, plan, g.side, ctx.design)
            door3 = next(
                b
                for b in v3.openings
                if b.kind == "door" and (b.x0, b.x1) == (round(g.t0), round(g.t1))
            )
            assert door3.hinge is None
            found += 1
    assert found > 0


@pytest.mark.parametrize("slug", SLUGS)
def test_plumbing_anchored_to_fixture_center(slug: str) -> None:
    """Выводы воды на развёртке: знаки рядом, привязка в цепочке к центру прибора, как на
    листе 12; знак у угла не выходит за стену (ревью G5, п. 6)."""
    ctx, plans, _ = built(slug)
    els, _ = elevations.run(ctx.model, plans, ctx.design, FIELD)
    seen = 0
    for e in els:
        v = elevations.view(ctx.model, plans[e.room_id], e.side, ctx.design)
        water = [mk for mk in v.marks if mk.kind in ("cold", "hot")]
        for mk in water:
            assert 0 <= mk.x <= v.length
        centers = {mk.at for mk in v.marks if mk.kind in ("cold", "hot", "sewer")}
        for p in ctx.design.plumbing:
            if p.room_id != e.room_id or not p.wall_id or not p.outlets:
                continue
            got = elevations.from_wall(ctx.model, plans[e.room_id], p.wall_id, p.offset)
            if got and got[0] == e.side:
                assert got[1] in centers
                seen += 1
    assert seen > 0


def test_merged_marks_go_to_second_chain_row() -> None:
    """Выключатель и розетка ближе 6 мм на бумаге: второй знак уходит во второй ряд цепочки,
    привязка есть у каждого; поле развёртки ниже на шаг ряда (ревью G5, п. 7)."""
    v = elevations.View("r1", "N", "w1", 3000, 2700)
    v.marks += [
        elevations.Mark(900, 300, "socket"),
        elevations.Mark(1000, 900, "switch"),  # 100 мм = 3,3 мм на бумаге при 1:30
        elevations.Mark(2000, 300, "socket"),
    ]
    rows = elevations.chain_rows(v, 30)
    assert rows == [[0, 900, 2000, 3000], [0, 1000, 3000]]
    one = elevations.View("r1", "N", "w1", 3000, 2700, marks=[elevations.Mark(900, 300, "socket")])
    assert elevations.size_mm(v, 30)[1] == elevations.size_mm(one, 30)[1] + elevations.ROW_STEP
    assert elevations.chain_rows(elevations.View("r1", "N", "w1", 3000, 2700), 30) == []
    # бра над розеткой в 5 мм: одна привязка, второго ряда нет
    above = elevations.View("r1", "N", "w1", 3000, 2700)
    above.marks += [elevations.Mark(2450, 300, "socket"), elevations.Mark(2455, 1600, "light")]
    assert elevations.chain_rows(above, 30) == [[0, 2450, 3000]]


def test_chain_corner_and_row_limit() -> None:
    """Знак ближе 6 мм бумаги к углу получает короткий крайний размер; знаки сверх трёх рядов
    chain возвращает, run пишет задачу дизайнеру (повторное ревью G5, п. 7)."""
    v = elevations.View("r1", "N", "w1", 3000, 2700)
    v.marks += [
        elevations.Mark(100, 1000, "cold"),
        elevations.Mark(1500, 300, "socket"),
        elevations.Mark(2950, 500, "sewer"),
    ]
    rows, lost = elevations.chain(v, 25)
    assert rows == [[0, 100, 1500, 2950, 3000]] and lost == []
    alone = elevations.View("r1", "N", "w1", 3000, 2700, marks=[elevations.Mark(100, 1000, "cold")])
    assert elevations.chain(alone, 25) == ([[0, 100, 3000]], [])
    # две точки у одного угла ближе 6 мм друг к другу: вторая во втором ряду
    pair = elevations.View("r1", "N", "w1", 3000, 2700)
    pair.marks += [elevations.Mark(40, 300, "socket"), elevations.Mark(120, 900, "switch")]
    assert elevations.chain(pair, 25) == ([[0, 120, 3000], [0, 40, 3000]], [])
    dense = elevations.View("r1", "N", "w1", 3000, 2700)
    dense.marks += [elevations.Mark(1000 + 50 * i, 900, "switch") for i in range(5)]
    rows, lost = elevations.chain(dense, 30)
    assert len(rows) == elevations.MAX_ROWS
    placed = {x for r in rows for x in r[1:-1]}
    assert placed | set(lost) == {1000, 1050, 1100, 1150, 1200} and not placed & set(lost)


def test_corner_label_outside_wall_and_lost_to_designer() -> None:
    """Подпись короткого крайнего размера за углом стены; знаки сверх трёх рядов попадают в
    задачи дизайнера."""
    from app.generator.plan.elevation import drawing

    v = elevations.View("r1", "N", "w1", 3000, 2700, marks=[elevations.Mark(100, 1000, "cold")])
    _, texts, _, _ = drawing(v, 25, "x")
    label = next(t for t in texts if t.text == "100")
    assert label.at[0] < 0 and label.anchor == "end"

    ctx, plans, _ = built("demo-studio-27")
    rid = next(k for k, p in plans.items() if p.room.type == "bathroom_combined")
    pl = next(p for p in ctx.design.plumbing if p.room_id == rid and p.wall_id and p.outlets)
    extra = [
        pl.model_copy(update={"id": f"x{i}", "offset": pl.offset + 40 * i}) for i in range(1, 6)
    ]
    design = ctx.design.model_copy(update={"plumbing": [*ctx.design.plumbing, *extra]})
    _, todo = elevations.run(ctx.model, plans, design, FIELD)
    assert any("привязка знаков" in t for t in todo), todo


@pytest.mark.parametrize("scale", [25, 30])
def test_dense_packing_repeats_on_the_sheet(scale: int) -> None:
    """Плотная укладка не теряет стен, не вылезает за поле, а лист рисуется той же pack()."""
    ctx, plans, _ = built("demo-3k-68", "big_family_2k")
    w, h = 285.0, 235.0
    cands = elevations.pick(plans, ctx.design, ctx.model)
    views = [elevations.view(ctx.model, plans[r], s, ctx.design) for r, s, _ in cands]
    dense = elevations.pack_dense(views, scale, w, h)
    assert sorted(id(v) for sh in dense for v, _, _ in sh) == sorted(id(v) for v in views)
    assert len(dense) <= len(elevations.pack(views, scale, w, h))
    for sheet in dense:
        assert elevations.pack([v for v, _, _ in sheet], scale, w, h) == [sheet]
        for v, x, y in sheet:
            vw, vh = elevations.size_mm(v, scale)
            assert x + vw <= max(w, vw) and y + vh <= max(h, vh)
