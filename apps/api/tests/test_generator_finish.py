"""Полы, тёплый пол, плинтусы, потолки (план G4, задача 3)."""

import copy
from functools import cache

import pytest
from shapely.geometry import Polygon, box

from app.generator import finish, furnish
from app.generator.checks import footprint
from app.generator.electric import run as electric_run
from app.generator.geom import side_length
from app.generator.plan.measure import room_inner
from app.generator.sockets import BATH_ROOMS
from tests.test_generator_furnish import NO_LLM, ctx_for
from tests.test_generator_sockets import SLUGS


@cache
def built(slug: str, family: str = "family_2kids_cat"):
    ctx = ctx_for(slug, family)
    res = furnish.run(ctx, NO_LLM)
    electric_run(ctx, res)
    notes = finish.run(ctx, res.plans)
    return ctx, res.plans, notes


def fresh(slug: str = "demo-2k-54", profile_patch=None, meta_patch=None):
    ctx = ctx_for(slug, "family_2kids_cat")
    if profile_patch:
        ctx.profile = copy.deepcopy(ctx.profile)
        profile_patch(ctx.profile)
    if meta_patch:
        ctx.model = ctx.model.model_copy(deep=True)
        meta_patch(ctx.model.meta)
    res = furnish.run(ctx, NO_LLM)
    electric_run(ctx, res)
    notes = finish.run(ctx, res.plans)
    return ctx, res.plans, notes


@pytest.mark.parametrize("slug", SLUGS)
def test_floor_areas_and_thresholds(slug: str) -> None:
    ctx, plans, notes = built(slug)
    d = ctx.design
    assert notes == []
    names = {r.id: r.name for r in ctx.model.rooms}
    main = {f.room_id: f for f in d.floors if f.zone != "kitchen_work"}
    for rid, plan in plans.items():
        if rid not in main:
            continue
        area = Polygon(room_inner(ctx.model, plan.room)).area / 1e6
        total = sum(f.area_m2 for f in d.floors if f.room_id == rid)
        assert abs(total - area) <= 0.01 * area + 0.02, plan.room.name
    for f in d.floors:
        if not f.threshold:
            continue
        assert f"«{names[f.room_id]}»" not in f.threshold  # не внутри своего помещения
        for other_id, other in main.items():
            if f"«{names[other_id]}»" in f.threshold:
                assert other.material != main[f.room_id].material


def test_kitchen_living_tile_zone_without_threshold() -> None:
    ctx, _, _ = built("demo-euro2-44")
    kl = next(r for r in ctx.model.rooms if r.type == "kitchen_living")
    mine = [f for f in ctx.design.floors if f.room_id == kl.id]
    assert {f.zone for f in mine} == {"room", "kitchen_work"}
    assert all(not f.threshold or kl.name not in f.threshold for f in mine)


@pytest.mark.parametrize("slug", SLUGS)
def test_warm_floor_not_under_fixtures_and_thermostat_grouped(slug: str) -> None:
    ctx, plans, _ = built(slug)
    d = ctx.design
    assert d.warm_floors
    groups = {g.id: g for g in d.electric.groups}
    for w in d.warm_floors:
        assert plans[w.room_id].room.type in BATH_ROOMS
        poly = Polygon([(p.x, p.y) for p in w.polygon])
        for f in d.furniture:
            if f.room_id == w.room_id:
                r = footprint(f)
                assert poly.intersection(box(r.x0, r.y0, r.x1, r.y1)).area < 1
        sock = next(s for s in d.electric.sockets if s.id == w.thermostat_socket_id)
        assert sock.purpose == "thermostat" and sock.h == 900
        assert groups[sock.group].rcd_ma == 30


def test_no_warm_floor_no_thermostat() -> None:
    def patch(p):
        p["climate"]["warm_floor"] = ["none"]

    ctx, _, _ = fresh(profile_patch=patch)
    assert ctx.design.warm_floors == []
    assert not [s for s in ctx.design.electric.sockets if s.purpose == "thermostat"]
    assert not [g for g in ctx.design.electric.groups if g.title.startswith("Тёплый пол")]


def test_skirting_skips_doors_and_wardrobes() -> None:
    ctx, plans, _ = built("demo-2k-54")
    d = ctx.design
    assert not [s for s in d.skirting if plans[s.room_id].room.type in BATH_ROOMS]
    for rid, plan in plans.items():
        mine = [s for s in d.skirting if s.room_id == rid]
        if not mine:
            continue
        perimeter = sum(side_length(plan.rect, s) for s in plan.wall_ids)
        doors = sum(g.t1 - g.t0 for g in plan.gaps if g.kind in ("door", "arch", "balcony_door"))
        built_in = [
            f
            for f in d.furniture
            if f.room_id == rid and (f.type.startswith("wardrobe") or f.type.startswith("kitchen_"))
        ]
        total = sum(s.length_mm for s in mine)
        assert total <= perimeter - doors
        if built_in:
            assert total <= perimeter - doors - min(f.size.w for f in built_in)


def test_low_ceiling_not_lowered() -> None:
    def patch(meta):
        meta.ceiling_height = 2450

    ctx, _, notes = fresh(meta_patch=patch)
    assert all(c.level_mm >= 2390 for c in ctx.design.ceilings)
    assert all(c.type == "paint" for c in ctx.design.ceilings)
    assert any("потолок низкий" in n for n in notes)


def test_ceiling_level_and_curtain_niche() -> None:
    ctx, plans, _ = built("demo-2k-54")
    for c in ctx.design.ceilings:
        assert c.level_mm == ctx.model.meta.ceiling_height - 60 - 50
        has_window = any(g.kind == "window" for g in plans[c.room_id].gaps)
        if c.curtain_niche:
            assert has_window
