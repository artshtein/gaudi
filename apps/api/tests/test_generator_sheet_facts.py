"""Невозможные вещи и противоречия на листах, найденные глазами на пяти планировках (D-085)."""

from functools import cache
from itertools import combinations

import pytest

from app.core.config import get_settings
from app.generator import pipeline
from app.generator.cases import build_case
from app.generator.checks import footprint
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.geom import Rect, world_to_local
from app.generator.rules import rule
from app.generator.walls import NEAR_WALL, from_wall
from app.llm.client import LlmClient

CASES = [
    ("demo-studio-27", "single_studio"),
    ("demo-1k-38", "couple_euro2"),
    ("demo-euro2-44", "family_2kids_cat"),
    ("demo-2k-54", "big_family_2k"),
    ("demo-3k-68", "rent_out"),
]


@cache
def built(slug: str, family: str):
    llm = LlmClient(get_settings().model_copy(update={"llm_provider": "none"}))
    package = build_case(slug, family)
    design = empty_design("t", 1, 1, str(package["concept"]["slug"]))
    ctx = make_context(package, design)
    furnished, _, _ = pipeline.prepare(ctx, llm)
    return ctx, furnished.plans


@pytest.mark.parametrize("case", CASES)
def test_every_shower_has_water_and_drain(case) -> None:
    ctx, _ = built(*case)
    showers = [f for f in ctx.design.furniture if f.type.startswith("shower")]
    got = [p for p in ctx.design.plumbing if p.fixture == "shower"]
    assert len(got) == len(showers)
    for p in got:
        assert {o.kind for o in p.outlets} == {"cold", "hot", "sewer"}


@pytest.mark.parametrize("case", CASES)
def test_electric_keeps_away_from_any_shower(case) -> None:
    ctx, plans = built(*case)
    limit = int(rule("electric", "socket.from_water_min"))
    for f in ctx.design.furniture:
        if not f.type.startswith("shower"):
            continue
        plan = plans[f.room_id]
        zone = footprint(f).inflate(limit)
        points = [s for s in ctx.design.electric.sockets if s.purpose != "mirror"]
        for s in [*points, *ctx.design.electric.switches]:
            got = (
                from_wall(ctx.model, plan, s.wall_id, s.offset) if s.room_id == f.room_id else None
            )
            if got is None:
                continue
            t0, t1, d0, _ = world_to_local(plan.rect, got[0], zone)
            assert not (d0 <= 0 and t0 < got[1] < t1), (s.id, s.h)


@pytest.mark.parametrize("case", CASES)
def test_wall_lights_hang_on_a_wall(case) -> None:
    """Бра не в проёме двери или окна и не ближе своей ширины друг к другу."""
    ctx, plans = built(*case)
    seen = []
    for x in ctx.design.electric.lights:
        if x.kind != "wall":
            continue
        plan = plans[x.room_id]
        q = Rect(x.position.x, x.position.y, x.position.x + 1, x.position.y + 1)
        side, t = min(
            ((s, world_to_local(plan.rect, s, q)) for s in plan.wall_ids), key=lambda v: v[1][2]
        )
        assert t[2] <= NEAR_WALL
        for g in plan.gaps:
            if g.side == side:
                assert not g.t0 - 100 < t[0] < g.t1 + 100, (x.id, g.kind)
        seen.append((x.room_id, side, t[0], x.id))
    for a, b in combinations(seen, 2):
        if a[:2] == b[:2]:
            assert abs(a[2] - b[2]) >= 200, (a, b)


@pytest.mark.parametrize("case", CASES)
def test_thermostat_is_near_its_room(case) -> None:
    """Терморегулятор стоит у двери своего помещения, а не у мастер-выключателя на входе."""
    ctx, plans = built(*case)
    socks = {s.id: s for s in ctx.design.electric.sockets}
    for wf in ctx.design.warm_floors:
        s = socks.get(wf.thermostat_socket_id or "")
        if s is None or s.room_id == wf.room_id:
            continue
        doors = {g.opening_id for g in plans[wf.room_id].gaps if g.opening_id}
        host = plans[s.room_id]
        got = from_wall(ctx.model, host, s.wall_id, s.offset)
        assert got
        r = [g for g in host.gaps if g.opening_id in doors]
        from app.generator.geom import side_point

        p = side_point(host.rect, *got)
        d = min(
            abs(p[0] - q[0]) + abs(p[1] - q[1])
            for g in r
            for q in (side_point(host.rect, g.side, g.t0), side_point(host.rect, g.side, g.t1))
        )
        assert d <= 1200, d
