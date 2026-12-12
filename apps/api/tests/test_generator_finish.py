"""Полы, тёплый пол, плинтусы, потолки (план G4, задача 3)."""

import copy
from functools import cache

import pytest
from shapely.geometry import Polygon, box

from app.generator import finish, furnish
from app.generator.checks import footprint
from app.generator.electric import run as electric_run
from app.generator.geom import side_length
from app.generator.pipeline import prepare
from app.generator.plan.measure import room_inner
from app.generator.sockets import BATH_ROOMS
from tests.test_generator_furnish import NO_LLM, ctx_for
from tests.test_generator_sockets import SLUGS


@cache
def built(slug: str, family: str = "family_2kids_cat"):
    """Те же шаги, что в генераторе до развёрток, с сантехникой (pipeline.prepare)."""
    ctx = ctx_for(slug, family)
    res, _, notes = prepare(ctx, NO_LLM)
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


# ── стены (план G5, задача 2) ────────────────────────────────────────────────


def _manual_wall_area(ctx, plan) -> float:
    """Независимо: периметр × высота до потолка − проёмы по сторонам помещения."""
    ops = {o.id: o for o in ctx.model.openings}
    level = next(c.level_mm for c in ctx.design.ceilings if c.room_id == plan.room.id)
    total = sum(side_length(plan.rect, s) for s in plan.wall_ids) * level
    for g in plan.gaps:
        if g.side in plan.wall_ids and g.opening_id in ops:
            o = ops[g.opening_id]
            total -= (g.t1 - g.t0) * min(
                o.height, level - (o.sill_height if o.type == "window" else 0)
            )
    return total / 1e6


@pytest.mark.parametrize("slug", SLUGS)
def test_wall_areas_match_manual_count(slug: str) -> None:
    ctx, plans, _ = built(slug)
    for rid, plan in plans.items():
        mine = [w for w in ctx.design.walls_finish if w.room_id == rid]
        if not mine:
            continue
        manual = _manual_wall_area(ctx, plan)
        got = sum(w.area_m2 for w in mine)
        assert abs(got - manual) <= 0.02 * manual, (plan.room.name, got, manual)


def test_backsplash_only_over_counter_in_kitchen_living() -> None:
    ctx, plans, _ = built("demo-euro2-44")
    kl = next(p for p in plans.values() if p.room.type == "kitchen_living")
    splash = [
        w for w in ctx.design.walls_finish if w.room_id == kl.room.id and w.zone == "backsplash"
    ]
    assert splash
    counter = ctx.design.kitchen.counter_h
    for w in splash:
        assert (w.h0, w.h1) == (counter, counter + 600)
        assert w.material == ctx.concept["materials"]["backsplash"]
    mods = [
        f for f in ctx.design.furniture if f.room_id == kl.room.id and f.type.startswith("kitchen_")
    ]
    assert sum(w.b - w.a for w in splash) <= sum(f.size.w for f in mods)


@pytest.mark.parametrize("slug", SLUGS)
def test_backsplash_only_on_walls_the_counter_faces(slug: str) -> None:
    """Торец гарнитура у соседней стены фартука не даёт: фартук только у стены за спинками
    нижних модулей (ROT_SIDE), по их длине."""
    from app.generator.checks import ROT_SIDE

    ctx, plans, _ = built(slug)
    for w in (w for w in ctx.design.walls_finish if w.zone == "backsplash"):
        plan = plans[w.room_id]
        side = next(s for s, wid in plan.wall_ids.items() if wid == w.wall_id)
        facing = [
            f
            for f in ctx.design.furniture
            if f.room_id == w.room_id
            and f.type.startswith("kitchen_")
            and f.size.h <= finish.COUNTER_MAX_H
            and (ROT_SIDE[f.rotation] == side or f.type == "kitchen_corner")
        ]
        assert facing, f"{slug}: фартук у стены {side} без модулей спинкой к ней"
        assert w.b - w.a <= sum(f.size.w for f in facing) + 10


def test_accent_in_kitchen_living_not_on_backsplash() -> None:
    from app.generator.rules import rule

    allowed = set(rule("finish", "walls.accent_rooms"))
    assert "kitchen_living" in allowed and "kids" not in allowed
    for slug in SLUGS:
        ctx, plans, _ = built(slug, "single_studio")
        for w in (w for w in ctx.design.walls_finish if w.zone == "accent"):
            assert plans[w.room_id].room.type in allowed
            assert not any(
                b.zone == "backsplash" and b.wall_id == w.wall_id for b in ctx.design.walls_finish
            )


def test_wall_finish_from_catalog_every_concept() -> None:
    """Каждая концепция каталога задаёт материалы стен данными: подписи без обрывков текста,
    номера цветов в пределах палитры, у акцента другой код, чем у основных стен."""
    from pathlib import Path

    import yaml

    from app.core.config import get_settings

    data = yaml.safe_load(
        (Path(get_settings().packages_dir) / "concepts" / "concepts.yaml").read_text()
    )
    for c in data["concepts"]:
        wf = c["wall_finish"]
        assert 0 <= wf["main_color"] < len(c["palette"]) and 0 <= wf["accent_color"] < len(
            c["palette"]
        )
        main, mc, acc, ac, todo = finish.wall_finish(c)
        assert todo == []
        for label in (main, acc):
            assert (
                label
                and " и," not in label
                and ",," not in label
                and "акцентная стена" not in label
            )
            assert not label.endswith((",", " и"))
        assert (main, mc) != (acc, ac), c["slug"]  # иначе акцент сольётся с основным кодом


def test_wall_finish_fallback_without_block() -> None:
    main, mc, acc, ac, todo = finish.wall_finish(
        {
            "materials": {"walls": "краска белая"},
            "palette": [{"hex": "#FFFFFF"}, {"hex": "#EEEEEE"}],
        }
    )
    assert main == acc == "краска белая" and mc and ac and mc.hex != ac.hex and todo


def test_accent_uses_concept_accent_material() -> None:
    ctx, _, _ = built("demo-euro2-44", "single_studio")
    wf = ctx.concept["wall_finish"]
    acc = [w for w in ctx.design.walls_finish if w.zone == "accent"]
    want = ctx.concept["palette"][wf["accent_color"]]["hex"]
    assert acc and all(w.material == wf["accent"] and w.color and w.color.hex == want for w in acc)


def test_odd_shaped_room_goes_to_todo() -> None:
    """Помещение сложной формы без отделки стен не пропадает молча."""
    from dataclasses import replace

    ctx = ctx_for("demo-2k-54", "family_2kids_cat")
    res = furnish.run(ctx, NO_LLM)
    electric_run(ctx, res)
    kid = next(r for r, p in res.plans.items() if p.room.type == "kitchen")
    plans = {**res.plans, kid: replace(res.plans[kid], is_rect=False)}
    finish.run(ctx, plans)
    assert not any(w.room_id == kid for w in ctx.design.walls_finish)
    assert any("сложной формы" in t and plans[kid].room.name in t for t in ctx.design.designer_todo)


def test_bathroom_tiled_to_ceiling() -> None:
    ctx, plans, _ = built("demo-2k-54")
    for rid, plan in plans.items():
        if plan.room.type not in BATH_ROOMS:
            continue
        mine = [w for w in ctx.design.walls_finish if w.room_id == rid]
        assert mine and {w.zone for w in mine} == {"tile"}
        level = next(c.level_mm for c in ctx.design.ceilings if c.room_id == rid)
        assert all(w.h1 == level for w in mine)


def test_accent_one_wall_and_codes_unique() -> None:
    ctx, _, _ = built("demo-3k-68")
    acc = [w for w in ctx.design.walls_finish if w.zone == "accent"]
    if ctx.concept.get("accents", "none") == "none":
        assert acc == []
    rooms = [w.room_id for w in acc]
    assert len(rooms) == len(set(rooms))
    pairs: dict[str, tuple] = {}
    for w in ctx.design.walls_finish:
        key = (w.material, w.color.hex if w.color else "")
        assert pairs.setdefault(w.code, key) == key
