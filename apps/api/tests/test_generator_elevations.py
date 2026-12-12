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


def test_studio_gets_bigger_scale() -> None:
    ctx, plans, _ = built("demo-studio-27")
    els, _ = elevations.run(ctx.model, plans, ctx.design, (285.0, 235.0))
    assert els and els[0].scale == 25
