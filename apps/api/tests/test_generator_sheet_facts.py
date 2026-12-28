"""Невозможные вещи и противоречия на листах, найденные глазами на пяти планировках (D-085)."""

from functools import cache
from itertools import combinations

import pytest

from app.core.config import get_settings
from app.generator import elevations, finish, pipeline
from app.generator.cases import build_case
from app.generator.checks import footprint
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.geom import Rect, side_point, world_to_local
from app.generator.rules import rule
from app.generator.sheets import sockets_table, zones
from app.generator.sheets.electric import strip_span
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
        p = side_point(host.rect, *got)
        d = min(
            abs(p[0] - q[0]) + abs(p[1] - q[1])
            for g in r
            for q in (side_point(host.rect, g.side, g.t0), side_point(host.rect, g.side, g.t1))
        )
        assert d <= 1200, d


@pytest.mark.parametrize("case", CASES)
def test_finish_areas_match_explication(case) -> None:
    """Площадь пола и потолка на листах 14 и 16 та же, что в экспликации листа 3."""
    ctx, _ = built(*case)
    area = {r.id: r.area_m2 for r in ctx.model.rooms}
    for c in ctx.design.ceilings:
        assert c.area_m2 == area[c.room_id]
    for f in ctx.design.floors:
        if f.zone == "wet":
            assert f.area_m2 == area[f.room_id]


@pytest.mark.parametrize(
    ("text", "wall", "floor"),
    [
        ("плитка белая 20×20 и пол под терраццо", "плитка белая 20×20", "плитка под терраццо"),
        ("плитка белая с синей затиркой, пол в клетку", "плитка белая с синей затиркой", "плитка в клетку"),
        ("плитка мятная 7,5×30 и белый пол", "плитка мятная 7,5×30", "плитка, белый пол"),
        ("плитка терракота 10×10 и сливочные стены", "сливочные стены", "плитка терракота 10×10"),
        ("микроцемент графит", "микроцемент графит", "микроцемент графит"),
    ],
)  # fmt: skip
def test_bath_material_is_split_between_walls_and_floor(text, wall, floor) -> None:
    assert finish.bath_materials(text) == (wall, floor)


@pytest.mark.parametrize("case", CASES)
def test_elevation_outputs_are_not_sockets(case) -> None:
    """Вытяжка, зеркало, кондиционер и терморегулятор на развёртке выводы, как на листах 19-20."""
    ctx, plans = built(*case)
    outs = [
        s
        for s in ctx.design.electric.sockets
        if s.purpose in ("ac", "hood", "mirror", "thermostat")
    ]
    assert outs
    for s in outs:
        plan = plans[s.room_id]
        side, t = from_wall(ctx.model, plan, s.wall_id, s.offset)
        marks = elevations.view(ctx.model, plan, side, ctx.design).marks
        assert [k.kind for k in marks if (k.x, k.h) == (t, s.h)] == ["output"]


@pytest.mark.parametrize("case", CASES)
def test_counter_strip_is_drawn_over_the_counter(case) -> None:
    ctx, plans = built(*case)
    for x in ctx.design.electric.lights:
        if x.kind != "led_strip":
            continue
        plan = plans[x.room_id]
        side, a, b = strip_span(ctx, plan, x)
        assert (a, b) in finish.counter_spans(plan, side, ctx.design)


@pytest.mark.parametrize("case", CASES)
def test_switch_table_says_whose_light(case) -> None:
    ctx, _ = built(*case)
    lights = {x.id: x.room_id for x in ctx.design.electric.lights}
    names = {r.id: r.name for r in zones.renamed(ctx).rooms}
    got = [r for r in sockets_table.rows(ctx) if "кл." in r.kind]
    for sw, row in zip(ctx.design.electric.switches, got, strict=True):
        assert row.room == names[sw.room_id]
        if sw.kind == "master":
            assert row.purpose == "весь свет"
        elif foreign := {lights[c] for c in sw.controls} - {sw.room_id}:
            assert all(names[r] in row.purpose for r in foreign)
