"""Шаг электрики: группы и проверки H7, H8, H10 (план G3, задача 4)."""

from functools import cache

import pytest

from app.generator import electric, furnish
from app.generator.checks import footprint
from app.generator.geom import world_to_local
from app.generator.lighting import _handle_end
from app.generator.walls import Spot, from_wall, to_wall
from tests.test_generator_furnish import NO_LLM, ctx_for
from tests.test_generator_sockets import SLUGS


@cache
def built(slug: str, family: str):
    ctx = ctx_for(slug, family)
    res = furnish.run(ctx, NO_LLM)
    notes = electric.run(ctx, res)
    return ctx, res.plans, notes


def fresh(slug: str = "demo-2k-54", family: str = "family_2kids_cat"):
    ctx, plans, _ = built(slug, family)
    return ctx, plans, ctx.design.model_copy(deep=True)


def codes(ctx, plans, design) -> list[str]:
    return [v.code for v in electric.check(ctx.model, plans, design)]


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("family", ["couple_euro2", "family_2kids_cat"])
def test_no_violations_and_everything_grouped(slug: str, family: str) -> None:
    ctx, plans, notes = built(slug, family)
    el = ctx.design.electric
    assert notes == []
    assert electric.check(ctx.model, plans, ctx.design) == []
    gids = {g.id for g in el.groups}
    assert all(x.group in gids for x in el.lights)
    assert all(s.group in gids for s in el.sockets if s.purpose not in electric.LOW_VOLTAGE)
    by_id = {g.id: g for g in el.groups}
    for s in el.sockets:
        room = plans[s.room_id].room.type
        if s.group and (room in electric.BATH_ROOMS or s.purpose == "washer"):
            assert by_id[s.group].rcd_ma == 30
    assert all(g.title for g in el.groups)


def _move(ctx, plans, s, side, t) -> None:
    s.wall_id, s.offset = to_wall(ctx.model, plans[s.room_id], Spot(side, t))


def test_h7_corner_furniture_water() -> None:
    ctx, plans, design = fresh()
    assert codes(ctx, plans, design) == []
    s = next(x for x in design.electric.sockets if x.purpose == "general")
    side, _ = from_wall(ctx.model, plans[s.room_id], s.wall_id, s.offset)
    _move(ctx, plans, s, side, 40)
    assert "H7" in codes(ctx, plans, design)

    ctx, plans, design = fresh()
    ward = next(f for f in design.furniture if f.type.startswith("wardrobe"))
    plan = plans[ward.room_id]
    s = next(x for x in design.electric.sockets if x.h == 300)
    s.room_id = ward.room_id
    for side in plan.wall_ids:
        t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(ward))
        if d0 <= 100:
            _move(ctx, plans, s, side, (t0 + t1) // 2)
            break
    found = electric.check(ctx.model, plans, design)
    assert any(v.code == "H7" and "за мебелью" in v.text for v in found)

    ctx, plans, design = fresh()
    sink = next(f for f in design.furniture if f.type == "bath_sink")
    plan = plans[sink.room_id]
    s = next(
        x for x in design.electric.sockets if x.room_id == sink.room_id and x.purpose != "mirror"
    )
    for side in plan.wall_ids:
        t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(sink))
        if d0 <= 100:
            _move(ctx, plans, s, side, t1 + 150)
            break
    found = electric.check(ctx.model, plans, design)
    assert any(v.code == "H7" and "к воде" in v.text for v in found)


def test_h8_keys_hinge_side_and_bed() -> None:
    ctx, plans, design = fresh()
    design.electric.switches[0].keys = 3
    assert "H8" in codes(ctx, plans, design)

    ctx, plans, design = fresh()
    moved = False
    for k in design.electric.switches:
        plan = plans[k.room_id]
        for g in plan.gaps:
            handle = _handle_end(ctx.model, plan, g) if g.kind == "door" else None
            if handle is None or not g.swing_in:
                continue
            hinge = g.t0 if handle == g.t1 else g.t1
            t = hinge - 200 if hinge == g.t0 else hinge + 200
            _move(ctx, plans, k, g.side, t)
            moved = True
            break
        if moved:
            break
    assert moved
    found = electric.check(ctx.model, plans, design)
    assert any(v.code == "H8" and "за открытой дверью" in v.text for v in found)

    ctx, plans, design = fresh()
    design.electric.switches = [k for k in design.electric.switches if k.h != 700]
    found = electric.check(ctx.model, plans, design)
    assert any(v.code == "H8" and "от кровати" in v.text for v in found)


def test_h10_counts() -> None:
    ctx, plans, design = fresh()
    first = next(s for s in design.electric.sockets if s.purpose == "bedside")
    design.electric.sockets.remove(first)
    found = electric.check(ctx.model, plans, design)
    assert any(v.code == "H10" and "у кроватей" in v.text for v in found)

    ctx, plans, design = fresh()
    design.electric.sockets = [s for s in design.electric.sockets if s.purpose != "general"]
    assert "H10" in codes(ctx, plans, design)

    ctx, plans, design = fresh()
    design.electric.sockets = [s for s in design.electric.sockets if s.purpose != "kitchen_counter"]
    found = electric.check(ctx.model, plans, design)
    assert any(v.code == "H10" and "столешницей" in v.text for v in found)
