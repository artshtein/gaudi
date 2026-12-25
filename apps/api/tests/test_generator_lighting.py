"""Свет и выключатели (план G3, задача 3)."""

import copy
from math import hypot

import pytest

from app.generator import lighting, sockets
from app.generator.analyze import analyze, entry_doors
from app.generator.lighting import SCENE_ROOMS, _handle_end
from app.generator.walls import face_point, from_wall
from app.generator.zoning import HABITABLE
from tests.test_generator_sockets import SLUGS, run

FAMILIES = ("couple_euro2", "family_2kids_cat")


def electric(slug: str, family: str, profile: dict | None = None, plans=None):
    ctx, p, out, _ = run(slug, family)
    plans = plans or p
    profile = profile or ctx.profile
    if profile is not ctx.profile:
        out, _ = sockets.place(ctx.model, plans, ctx.design, profile)
    ls = lighting.lights(ctx.model, plans, ctx.design, out, profile)
    ks, notes = lighting.switches(ctx.model, plans, ctx.design, out, ls, profile)
    return ctx, plans, out, ls, ks, notes


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("family", FAMILIES)
def test_scenarios_keys_and_control(slug: str, family: str) -> None:
    _, plans, _, ls, ks, notes = electric(slug, family)
    assert notes == []
    for rid, plan in plans.items():
        if plan.is_rect and plan.room.type in SCENE_ROOMS:
            assert len({x.scenario for x in ls if x.room_id == rid}) >= 2, plan.room.name
    assert all(k.keys <= 2 for k in ks)
    controlled = {i for k in ks for i in k.controls}
    assert all(x.id in controlled for x in ls if x.kind != "floor")


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("family", FAMILIES)
def test_switch_on_handle_side_not_behind_leaf(slug: str, family: str) -> None:
    ctx, plans, _, _, ks, _ = electric(slug, family)
    for k in ks:
        if k.h != 900:
            continue
        plan = plans[k.room_id]
        side, t = from_wall(ctx.model, plan, k.wall_id, k.offset)
        for g in plan.gaps:
            handle = _handle_end(ctx.model, plan, g) if g.kind == "door" else None
            if g.side != side or handle is None or not g.swing_in:
                continue
            hinge = g.t0 if handle == g.t1 else g.t1
            leaf = g.t1 - g.t0
            on_hinge_side = (t < g.t0) if hinge == g.t0 else (t > g.t1)
            assert not (on_hinge_side and abs(t - hinge) < leaf + 50), (k, g)


@pytest.mark.parametrize("slug", SLUGS)
def test_bedroom_light_off_from_bed(slug: str) -> None:
    found = 0
    for family in FAMILIES:
        ctx, _, _, ls, ks, _ = electric(slug, family)
        for bed in [f for f in ctx.design.furniture if f.type == "bed_double"]:
            found += 1
            room = bed.room_id
            general = {x.id for x in ls if x.room_id == room and x.scenario == "general"}
            at_bed = [
                k for k in ks if k.room_id == room and k.h == 700 and general & set(k.controls)
            ]
            assert at_bed and all(k.kind == "pass" for k in at_bed)
    assert found


def test_lamps_only_gives_floor_lamps_at_sockets() -> None:
    ctx, *_ = run("demo-2k-54", "family_2kids_cat")
    profile = copy.deepcopy(ctx.profile)
    profile["light"]["ceiling"] = ["lamps_only"]
    ctx, _, out, ls, _, notes = electric("demo-2k-54", "family_2kids_cat", profile)
    habitable = {r.id for r in ctx.model.rooms if r.type in HABITABLE}
    assert not [x for x in ls if x.room_id in habitable and x.kind in ("ceiling", "spot", "track")]
    floor = [x for x in ls if x.kind == "floor"]
    assert floor
    for x in floor:
        pts = [face_point(ctx.model, s.wall_id, s.offset, s.room_id) for s in out
               if s.room_id == x.room_id]  # fmt: skip
        assert min(hypot(px - x.position.x, py - x.position.y) for px, py in pts) <= 400
    for rid in habitable:
        assert len({x.scenario for x in ls if x.room_id == rid}) >= 2
    assert notes == []


def test_long_corridor_pass_and_master_at_entry() -> None:
    ctx, plans, _, _, ks, _ = electric("demo-2k-54", "family_2kids_cat")
    hall = next(p for p in plans.values() if p.entry and p.room.type == "hallway")
    assert max(hall.rect.w, hall.rect.h) > 4000
    mine = [k for k in ks if k.room_id == hall.room.id]
    passes = [k for k in mine if k.kind == "pass"]
    master = [k for k in mine if k.kind == "master"]
    assert len(passes) == 2 and len(master) == 1
    front = entry_doors(ctx.model)
    g = next(g for g in hall.gaps if g.opening_id in front)
    for k in (passes[0], master[0]):
        side, t = from_wall(ctx.model, hall, k.wall_id, k.offset)
        assert side == g.side and min(abs(t - g.t0), abs(t - g.t1)) <= 600


def test_sliding_door_gets_switch() -> None:
    ctx, *_ = run("demo-2k-54", "family_2kids_cat")
    model = ctx.model.model_copy(deep=True)
    plans = analyze(model)
    bed_room = next(f.room_id for f in ctx.design.furniture if f.type == "bed_double")
    door = next(g for g in plans[bed_room].gaps if g.kind == "door")
    for o in model.openings:
        if o.id == door.opening_id:
            o.swing = "sliding"
    plans = analyze(model)
    assert next(g for g in plans[bed_room].gaps if g.kind == "door").swing_in is None
    out, _ = sockets.place(model, plans, ctx.design, ctx.profile)
    ls = lighting.lights(model, plans, ctx.design, out, ctx.profile)
    ks, notes = lighting.switches(model, plans, ctx.design, out, ls, ctx.profile)
    # внутри у двери может стоять шкаф, тогда выключатель снаружи у той же двери
    own = {x.id for x in ls if x.room_id == bed_room}
    assert any(set(k.controls) & own and k.h == 900 for k in ks)
    assert not [n for n in notes if plans[bed_room].room.name in n]
