"""Розетки и электровыводы (план G3, задача 2)."""

from functools import cache

import pytest

from app.generator import furnish, sockets
from app.generator.analyze import analyze
from app.generator.checks import footprint
from app.generator.design import Furniture, Point, Size3, empty_design
from app.generator.geom import local_to_world, world_to_local
from app.generator.walls import NEAR_WALL, OPEN_BELOW, face_point, from_wall
from tests.test_generator_furnish import NO_LLM, ctx_for

SLUGS = ("demo-studio-27", "demo-1k-38", "demo-euro2-44", "demo-2k-54", "demo-3k-68")


@cache
def run(slug: str, family: str):
    ctx = ctx_for(slug, family)
    res = furnish.run(ctx, NO_LLM)
    out, notes = sockets.place(ctx.model, res.plans, ctx.design, ctx.profile)
    return ctx, res.plans, out, notes


def where(ctx, plans, s):
    got = from_wall(ctx.model, plans[s.room_id], s.wall_id, s.offset)
    assert got is not None, s
    return got


def of(ctx, s, room_type: str) -> bool:
    return next(r for r in ctx.model.rooms if r.id == s.room_id).type == room_type


def test_bed_gets_sockets_on_both_sides() -> None:
    ctx, plans, out, _ = run("demo-2k-54", "family_2kids_cat")
    bed = next(f for f in ctx.design.furniture if f.type == "bed_double")
    near = [s for s in out if s.room_id == bed.room_id and s.purpose == "bedside"]
    assert len(near) == 2 and all(s.count == 2 for s in near)
    assert all(s.h in (650, 300) for s in near)
    plan = plans[bed.room_id]
    ts = sorted(where(ctx, plans, s)[1] for s in near)
    side = where(ctx, plans, near[0])[0]
    t0, t1, _, _ = world_to_local(plan.rect, side, footprint(bed))
    assert ts[0] < t0 and ts[1] > t1


def test_kitchen_counter_sockets_not_near_sink() -> None:
    ctx, plans, out, _ = run("demo-2k-54", "family_2kids_cat")
    counter = [s for s in out if s.purpose == "kitchen_counter"]
    assert sum(s.count for s in counter) >= 4
    sink = next(f for f in ctx.design.furniture if f.type == "kitchen_sink")
    plan = plans[sink.room_id]
    for s in counter:
        side, t = where(ctx, plans, s)
        t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(sink))
        if d0 <= NEAR_WALL:
            assert t <= t0 - 300 or t >= t1 + 300
    hood = [s for s in out if s.purpose == "hood"]
    assert len(hood) == 1 and hood[0].h == 2200


@pytest.mark.parametrize("slug", SLUGS)
def test_bathroom_sockets_dry_and_ip44(slug: str) -> None:
    ctx, _, out, _ = run(slug, "family_2kids_cat")
    wet = [f for f in ctx.design.furniture if f.type in ("bath", "shower", "bath_sink")]
    for s in out:
        if not any(of(ctx, s, t) for t in ("bathroom", "bathroom_combined", "toilet")):
            continue
        assert s.ip == "IP44"
        if s.purpose == "mirror":
            continue
        x, y = face_point(ctx.model, s.wall_id, s.offset, s.room_id)
        for f in wet:
            if f.room_id == s.room_id:
                r = footprint(f)
                dx = max(r.x0 - x, x - r.x1, 0)
                dy = max(r.y0 - y, y - r.y1, 0)
                assert max(dx, dy) >= 600, (s, f.type)


def test_studio_sink_rule_only_at_kitchen_sink() -> None:
    ctx, plans, out, _ = run("demo-studio-27", "couple_euro2")
    room = [s for s in out if of(ctx, s, "kitchen_living")]
    assert any(s.purpose == "kitchen_counter" for s in room)
    assert all(s.ip == "IP20" for s in room)
    rid = room[0].room_id
    assert sockets.counted(out, rid) >= sockets.norm(plans[rid])


def test_hallway_closed_by_wardrobes_gives_note() -> None:
    ctx = ctx_for("demo-2k-54", "couple_euro2")
    plans = analyze(ctx.model)
    hall = next(p for p in plans.values() if p.room.type == "hallway")
    design = empty_design("case", 1, 1, "")
    rot = {"N": 0, "E": 90, "S": 180, "W": 270}
    for side in hall.wall_ids:
        L = hall.rect.w if side in ("N", "S") else hall.rect.h
        r = local_to_world(hall.rect, side, 0, L, 0, 300)
        w, d = (L, 300) if side in ("N", "S") else (300, L)
        design.furniture.append(
            Furniture(
                id=f"w{side}",
                type="wardrobe",
                room_id=hall.room.id,
                position=Point(x=r.x0, y=r.y0),
                rotation=rot[side],
                size=Size3(w=L, d=300, h=2400),
            )
        )
        assert (r.w, r.h) == (w, d)
    out, notes = sockets.place(ctx.model, {hall.room.id: hall}, design, {})
    assert not [s for s in out if s.h < 2400]
    assert any("по норме" in n and hall.room.name in n for n in notes)


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("family", ["couple_euro2", "family_2kids_cat"])
def test_no_socket_behind_furniture_and_norm_met(slug: str, family: str) -> None:
    ctx, plans, out, notes = run(slug, family)
    for s in out:
        plan = plans[s.room_id]
        side, t = where(ctx, plans, s)
        for g in plan.gaps:
            assert not (g.side == side and g.t0 - 100 < t < g.t1 + 100), s
        for f in ctx.design.furniture:
            if f.room_id != s.room_id or f.size.h + 50 <= s.h:
                continue
            if f.type in OPEN_BELOW and s.h < f.size.h:
                continue
            if s.purpose == "appliance" and f.type in sockets.KITCHEN_NEIGHBOURS:
                continue
            t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(f))
            assert not (d0 <= NEAR_WALL and t0 < t < t1), (s, f.type)
    for rid, plan in plans.items():
        need = sockets.norm(plan)
        if need and plan.is_rect:
            assert sockets.counted(out, rid) >= need or any(plan.room.name in n for n in notes)
