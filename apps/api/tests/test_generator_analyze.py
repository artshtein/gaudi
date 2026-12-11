"""Шаг 1 пайплайна: разбор помещений (docs/plans/2026-12-11-generator-g2.md, задача 1)."""

import pytest

from app.domain.apartment.model import Point
from app.generator.analyze import analyze
from app.generator.geom import Rect, local_to_world, side_length, to_side
from app.generator.rules import rule
from tests.test_generator_plan import SLUGS, model

PASSAGE = rule("placement", "passage.min")


# ------------------------------------------------------------------ geom
def test_rect_basics() -> None:
    a = Rect(0, 0, 1000, 500)
    assert (a.w, a.h, a.area) == (1000, 500, 500_000)
    assert a.overlap(Rect(900, 400, 2000, 2000)) == 100 * 100
    assert a.overlap(Rect(1000, 0, 2000, 500)) == 0  # касание не пересечение
    assert a.inflate(10) == Rect(-10, -10, 1010, 510)
    assert a.center == (500, 250)
    assert a.distance(Rect(1300, 900, 1400, 1000)) == 500  # 300 по X, 400 по Y


@pytest.mark.parametrize(
    ("side", "expected"),
    [
        ("N", Rect(100, 0, 300, 50)),
        ("E", Rect(950, 100, 1000, 300)),
        ("S", Rect(700, 450, 900, 500)),
        ("W", Rect(0, 200, 50, 400)),
    ],
)
def test_local_to_world_goes_clockwise(side: str, expected: Rect) -> None:
    room = Rect(0, 0, 1000, 500)
    assert local_to_world(room, side, 100, 300, 0, 50) == expected


def test_to_side_inverts_local_to_world() -> None:
    room = Rect(100, 200, 3100, 4200)
    for side in ("N", "E", "S", "W"):
        r = local_to_world(room, side, 250, 900, 0, 10)
        t = sorted(to_side(room, side, p) for p in ((r.x0, r.y0), (r.x1, r.y1)))
        assert t == [250, 900]
        assert side_length(room, side) == (3000 if side in "NS" else 4000)


# ------------------------------------------------------------------ analyze
@pytest.mark.parametrize("slug", SLUGS)
def test_demo_rooms_are_rectangles_with_doors(slug: str) -> None:
    m = model(slug)
    plans = analyze(m)
    assert set(plans) == {r.id for r in m.rooms}
    for p in plans.values():
        assert p.is_rect, p.room.name
        assert p.door_zones, f"{p.room.name}: нет ни одной двери"
        assert set(p.wall_ids) == {"N", "E", "S", "W"}
        for z in p.door_zones + p.window_zones + p.obstacles:
            assert z.overlap(p.rect) == z.area, f"{p.room.name}: зона вне комнаты"


@pytest.mark.parametrize("slug", SLUGS)
def test_one_entry_room(slug: str) -> None:
    plans = analyze(model(slug))
    entries = [p for p in plans.values() if p.entry]
    assert len(entries) == 1
    assert entries[0].room.type in ("hallway", "corridor")


@pytest.mark.parametrize("slug", SLUGS)
def test_wet_rooms_have_sewer(slug: str) -> None:
    plans = analyze(model(slug))
    for p in plans.values():
        if p.room.type in ("kitchen", "kitchen_living", "bathroom_combined", "bathroom", "toilet"):
            assert p.sewer is not None, p.room.name


@pytest.mark.parametrize("slug", SLUGS)
def test_windows_only_in_rooms_with_windows(slug: str) -> None:
    m = model(slug)
    plans = analyze(m)
    windows = [g for p in plans.values() for g in p.gaps if g.kind == "window"]
    assert len(windows) == sum(1 for o in m.openings if o.type == "window")
    for p in plans.values():
        assert len(p.window_zones) == sum(1 for g in p.gaps if g.kind == "window")


def test_gaps_match_opening_width() -> None:
    m = model("demo-2k-54")
    widths = {o.id: o.width for o in m.openings}
    for p in analyze(m).values():
        for g in p.gaps:
            assert 0 <= g.t0 < g.t1 <= side_length(p.rect, g.side)
            assert g.t1 - g.t0 == widths[g.opening_id], (p.room.name, g)


def test_inward_door_zone_is_leaf_deep_outward_is_passage() -> None:
    m = model("demo-2k-54")
    door = next(o for o in m.openings if o.type == "door" and o.swing != "none")
    rooms_with = [p for p in analyze(m).values() if any(g.opening_id == door.id for g in p.gaps)]
    assert len(rooms_with) == 2
    depths = sorted(_zone_depth(p, door.id) for p in rooms_with)
    assert depths == [PASSAGE, max(door.width, PASSAGE)]

    # поменяли сторону открывания: глубины поменялись местами
    flipped = door.swing.replace("_in", "_X").replace("_out", "_in").replace("_X", "_out")
    door.swing = flipped  # type: ignore[assignment]
    again = {
        p.room.id: _zone_depth(p, door.id)
        for p in analyze(m).values()
        if p.room.id in {r.room.id for r in rooms_with}
    }
    before = {p.room.id: _zone_depth(p, door.id) for p in rooms_with}
    assert all(again[k] != before[k] for k in again)


def _zone_depth(p, opening_id: str) -> int:
    g = next(g for g in p.gaps if g.opening_id == opening_id)
    probe = local_to_world(p.rect, g.side, (g.t0 + g.t1) // 2, (g.t0 + g.t1) // 2 + 1, 0, 1)
    z = next(z for z in p.door_zones if z.overlap(probe.inflate(1)))
    return z.h if g.side in "NS" else z.w


def test_fixed_items_become_obstacles() -> None:
    m = model("demo-2k-54")
    plans = analyze(m)
    total = sum(len(p.obstacles) for p in plans.values())
    assert total >= len([f for f in m.fixed if f.type != "riser_water"]) - 1


def test_l_shaped_room_is_not_rect() -> None:
    m = model("demo-2k-54")
    hall = next(r for r in m.rooms if r.type == "hallway")
    xs = sorted({p.x for p in hall.polygon})
    ys = sorted({p.y for p in hall.polygon})
    x0, x1, y0, y1 = xs[0], xs[-1], ys[0], ys[-1]
    mx, my = (x0 + x1) // 2, (y0 + y1) // 2
    hall.polygon = [
        Point(x=x0, y=y0), Point(x=mx, y=y0), Point(x=mx, y=my),
        Point(x=x1, y=my), Point(x=x1, y=y1), Point(x=x0, y=y1),
    ]  # fmt: skip
    p = analyze(m)[hall.id]
    assert not p.is_rect
