"""Стены помещения по настоящему контуру (D-105): отделка, плинтус и развёртки сложных комнат."""

from functools import cache
from itertools import pairwise
from math import hypot
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString

from app.domain.apartment.geometry import recompute
from app.domain.apartment.model import ApartmentModel
from app.generator import elevations, finish
from app.generator.analyze import analyze
from app.generator.cases import case_of
from app.generator.context import make_context
from app.generator.design import DesignModel, Furniture, Point, Size3, Socket, empty_design
from app.generator.drawing.layout import overlaps, text_box
from app.generator.geom import SIDES, side_length
from app.generator.pipeline import prepare
from app.generator.plan.elevation import drawing
from app.generator.plan.measure import along, room_inner, wall_dir
from app.generator.sheets import surfaces, walls
from app.generator.sockets import BATH_ROOMS
from app.generator.workzone import outline
from tests.test_generator_furnish import NO_LLM, ctx_for
from tests.test_generator_sockets import SLUGS
from tests.test_generator_workzone import plan_model

FIELD = (285.0, 235.0)
ELL = [(0, 0), (5000, 0), (5000, 4000), (2000, 4000), (2000, 1500), (0, 1500)]
SLANT = [(0, 0), (3000, 0), (2600, 5800), (0, 5800)]


def room(pts, typ="bedroom", openings=(), no_wall=()) -> ApartmentModel:
    """Помещение по осям стен 100 мм: стена w{i} на ребре i. no_wall: рёбра без стены."""
    n = len(pts)
    p = [{"x": x, "y": y} for x, y in pts]
    m = ApartmentModel.model_validate(
        {
            "meta": {"ceiling_height": 2700},
            "walls": [
                {"id": f"w{i}", "start": p[i], "end": p[(i + 1) % n], "thickness": 100}
                for i in range(n)
                if i not in no_wall
            ],
            "openings": [
                {
                    "id": f"o{k}",
                    "type": kind,
                    "wall_id": w,
                    "offset": off,
                    "width": wide,
                    "height": 2000 if kind == "door" else 1500,
                    "sill_height": 0 if kind == "door" else 800,
                }
                for k, (kind, w, off, wide) in enumerate(openings)
            ],
            "rooms": [{"id": "r1", "name": "Комната", "type": typ, "polygon": p}],
        }
    )
    return recompute(m)


def design(**kw) -> DesignModel:
    return DesignModel(order_id="o", apartment_version=1, profile_version=1, concept_slug="c", **kw)


def finished(m: ApartmentModel, d: DesignModel):
    plans = analyze(m)
    ctx = SimpleNamespace(concept={"materials": {"walls": "краска"}}, profile={}, design=d, model=m)
    d.walls_finish = finish.walls(m, plans, d, ctx)
    d.skirting = finish.skirting(m, plans, d)
    return plans


def test_l_shape_has_every_wall_of_the_contour() -> None:
    faces = analyze(room(ELL))["r1"].faces
    got = {f.wall_id: (f.length, f.side, f.on_zone) for f in faces}
    assert got == {
        "w0": (4900, "N", True),
        "w1": (3900, "E", True),
        "w2": (2900, "S", True),
        "w3": (2500, "W", True),
        "w4": (2000, "S", False),
        "w5": (1400, "W", False),
    }
    north = next(f for f in faces if f.wall_id == "w0")
    assert north.point(0) == (50, 50) and north.point(100, 30) == (150, 80)


def test_edge_without_wall_is_not_a_wall() -> None:
    faces = analyze(room(ELL, no_wall=(1,)))["r1"].faces
    assert {f.wall_id for f in faces} == {"w0", "w2", "w3", "w4", "w5"}


def test_wall_that_stops_halfway_gives_only_its_part() -> None:
    m = room(ELL)
    m.walls[1].end.y = 2500  # дальше комната открыта в соседнюю
    east = [f for f in analyze(m)["r1"].faces if f.side == "E"]
    assert [f.length for f in east] == [2500]  # от грани 50 до торца 2500 + 50


def test_slanted_wall_is_a_wall_of_its_real_length() -> None:
    m = room(SLANT, openings=[("window", "w1", 2000, 1000)])
    d = design()
    finished(m, d)
    slant = next(f for f in analyze(m)["r1"].faces if f.wall_id == "w1")
    pts = outline(room_inner(m, m.rooms[0])).exterior.coords
    real = max(hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(pts)
               if abs(a[0] - b[0]) > 10 and abs(a[1] - b[1]) > 10)  # fmt: skip
    assert abs(slant.length - real) <= 1 and slant.side == "E"
    ((t0, t1),) = [(g.t0, g.t1) for g in slant.gaps]
    assert t1 - t0 == 1000
    area = sum(w.area_m2 for w in d.walls_finish if w.wall_id == "w1")
    level = finish.wall_height(m, d, "r1")
    assert area == pytest.approx((slant.length * level - 1000 * 1500) / 1e6, abs=0.01)


def test_l_shape_skirting_and_paint_go_around_the_contour() -> None:
    # дверь в остатке комнаты, за пределами рабочей зоны
    m = room(ELL, openings=[("door", "w4", 500, 900)])
    d = design()
    finished(m, d)
    assert sum(s.length_mm for s in d.skirting) == 17600 - 900
    level = finish.wall_height(m, d, "r1")
    assert sum(w.area_m2 for w in d.walls_finish) == pytest.approx(
        (17600 * level - 900 * 2000) / 1e6, abs=0.03
    )
    assert len({w.wall_id for w in d.walls_finish}) == len(d.walls_finish) == 6


def test_built_in_furniture_cuts_skirting_of_the_long_wall() -> None:
    m = room(ELL)
    shelf = Furniture(
        id="f1",
        type="wardrobe",
        room_id="r1",
        position=Point(x=2050, y=50),
        size=Size3(w=1200, d=600, h=2400),
    )
    d = design(furniture=[shelf])
    plans = finished(m, d)
    spans = {f.wall_id: s for f, s in finish.skirting_spans(plans["r1"], d)}
    assert spans["w0"] == [(0, 2000), (3200, 4900)]
    assert spans["w3"] == [(0, 2500)]  # шкаф до неё не достаёт


def test_view_is_as_long_as_the_wall_not_the_zone() -> None:
    m = room(ELL, openings=[("window", "w0", 300, 1000)])
    sock = Socket(id="s1", room_id="r1", wall_id="w0", offset=3050, h=300)
    d = design()
    d.electric.sockets = [sock]
    plans = finished(m, d)
    v = elevations.view(m, plans["r1"], "N", d)
    assert v.length == 4900
    assert [(b.x0, b.x1) for b in v.openings] == [(250, 1250)]  # окно в остатке комнаты
    assert [mk.x for mk in v.marks] == [3000]
    assert elevations.view(m, plans["r1"], "W", d).length == 2500  # открытая часть не стена


def test_every_wall_of_a_complex_room_is_developed() -> None:
    m = room(ELL, openings=[("door", "w4", 500, 900)])
    d = design()
    plans = finished(m, d)
    els, todo = elevations.run(m, plans, d, FIELD)
    assert todo == []
    assert {e.wall_id for e in els} == {f"w{i}" for i in range(6)}
    assert els[0].wall_id == "w4"  # первая стена с дверью, дальше по часовой
    assert [e.wall_id for e in els] == ["w4", "w5", "w0", "w1", "w2", "w3"]
    nums = [elevations.wall_number(plans["r1"], elevations.face_of(plans["r1"], e)) for e in els]
    assert nums == [1, 2, 3, 4, 5, 6]


def test_narrow_ledge_is_counted_but_named_for_the_designer() -> None:
    notch = [(0, 0), (4000, 0), (4000, 3000), (1500, 3000), (1500, 2850), (0, 2850)]
    m = room(notch)
    d = design()
    plans = finished(m, d)
    els, todo = elevations.run(m, plans, d, FIELD)
    assert "w3" not in {e.wall_id for e in els} and len(els) == 5
    assert [t for t in todo if "150 мм" in t and "Комната" in t]
    assert sum(s.length_mm for s in d.skirting) == 2 * (3900 + 2900)


def test_elevation_overflow_names_the_walls() -> None:
    stairs = [(0, 0), (6000, 0), (6000, 4000), (4500, 4000), (4500, 3000), (3000, 3000)]
    m = room([*stairs, (3000, 2000), (0, 2000)])
    d = design()
    plans = finished(m, d)
    els, todo = elevations.run(m, plans, d, (60.0, 118.0))  # на лист входит одна стена
    assert len(els) == 6 and "Комната (стены 7, 8)" in todo[0]


@pytest.mark.parametrize("slug", SLUGS)
def test_rectangular_room_faces_are_its_sides(slug: str) -> None:
    for p in analyze(ctx_for(slug, "family_2kids_cat").model).values():
        assert p.is_rect
        want = [(s, p.wall_ids[s], side_length(p.rect, s)) for s in SIDES if s in p.wall_ids]
        assert [(f.side, f.wall_id, f.length) for f in p.faces] == want
        assert [(g.side, g.t0, g.t1) for f in p.faces for g in p.gaps if g.side == f.side] == [
            (f.side, g.t0, g.t1) for f in p.faces for g in f.gaps
        ]


@cache
def real(name: str):
    m = plan_model(name)
    ctx = make_context(case_of(m, name, "family_2kids_cat"), empty_design("case", 1, 1, ""))
    res, _, _ = prepare(ctx, NO_LLM)
    return ctx, res.plans


@pytest.mark.parametrize("name", ["vector-01", "vector-04"])
def test_real_plan_walls_match_the_contour(name: str) -> None:
    """Независимый счёт: длина контура на высоту минус проёмы, чья грань лежит на контуре."""
    ctx, plans = real(name)
    m, d = ctx.model, ctx.design
    odd = [p for p in plans.values() if not p.is_rect and p.room.type not in finish.NO_FLOOR]
    assert odd
    by_id = {w.id: w for w in m.walls}
    for p in odd:
        inner = outline(room_inner(m, p.room))
        assert sum(f.length for f in p.faces) == pytest.approx(inner.length, abs=120)
        level = finish.wall_height(m, d, p.room.id)
        holes = doors = 0.0
        for o in m.openings:
            w = by_id[o.wall_id]
            (ax, ay), (bx, by) = along(w, o.offset), along(w, o.offset + o.width)
            ux, uy = wall_dir(w)
            k = w.thickness / 2 + 30
            hit = max(
                inner.intersection(
                    LineString(
                        [(ax - uy * k * s, ay + ux * k * s), (bx - uy * k * s, by + ux * k * s)]
                    )
                ).length
                for s in (1, -1)
            )
            if hit < 50:
                continue
            sill = o.sill_height if o.type == "window" else 0
            holes += hit * min(o.height, level - sill)
            doors += hit if o.type != "window" else 0
        got = sum(w.area_m2 for w in d.walls_finish if w.room_id == p.room.id)
        assert got == pytest.approx((inner.length * level - holes) / 1e6, rel=0.02), p.room.name
        skirt = sum(s.length_mm for s in d.skirting if s.room_id == p.room.id)
        if p.room.type in BATH_ROOMS:
            assert skirt == 0
        else:
            assert 0 < skirt <= inner.length - doors + 120


@pytest.mark.parametrize("name", ["vector-01", "vector-04"])
def test_real_plan_kitchen_is_developed_with_its_units(name: str) -> None:
    ctx, plans = real(name)
    els, todo = elevations.run(ctx.model, plans, ctx.design, FIELD)
    kitchen = next(p for p in plans.values() if p.room.type == "kitchen_living")
    views = [
        elevations.view(ctx.model, kitchen, elevations.face_of(kitchen, e), ctx.design)
        for e in els
        if e.room_id == kitchen.room.id
    ]
    kinds = {b.kind for v in views for b in v.furniture}
    assert {"kitchen_sink", "kitchen_hob", "kitchen_upper"} <= kinds
    assert any(z.kind == "backsplash" for v in views for z in v.zones)
    for v in views:
        for b in v.furniture + v.zones + v.openings:
            assert 0 <= b.x0 < b.x1 <= v.length
        assert all(0 <= mk.x <= v.length for mk in v.marks)
    every = " ".join(ctx.design.designer_todo + todo)
    assert "отделку стен и развёртки сделает дизайнер" not in every


def test_real_plan_every_socket_of_a_complex_room_is_drawn_once() -> None:
    ctx, plans = real("vector-04")
    d = ctx.design
    for p in plans.values():
        if p.is_rect or p.room.type in finish.NO_FLOOR:
            continue
        marks = [
            mk
            for f in p.faces
            for mk in elevations.view(ctx.model, p, f, d).marks
            if mk.kind in ("socket", "output", "low", "switch")
        ]
        mine = [s for s in [*d.electric.sockets, *d.electric.switches] if s.room_id == p.room.id]
        assert mine and len(marks) == len(mine), p.room.name


def test_drawn_lines_match_the_ledgers() -> None:
    """Линии листов 15 и 21 той же длины, что строки ведомостей."""
    ctx, _ = real("vector-04")
    drawn = sum(
        hypot(ln.b[0] - ln.a[0], ln.b[1] - ln.a[1]) for ln in surfaces.skirting_lines(ctx, 50)
    )
    _, total = surfaces.skirting_rows(ctx)
    assert drawn == pytest.approx(total, abs=30)
    _, board = walls.walls_plate(ctx, 50)
    assert board.problems() == []


@pytest.mark.parametrize("name", ["vector-01", "vector-04"])
@pytest.mark.parametrize("scale", [50, 75])
def test_scheme_labels_do_not_cover_each_other(name: str, scale: int) -> None:
    ctx, plans = real(name)
    ctx.design.elevations, _ = elevations.run(ctx.model, plans, ctx.design, FIELD)
    _, board = walls.scheme_plate(ctx, scale)
    assert board.problems() == []


@pytest.mark.parametrize("length", [200, 530, 900, 3000])
def test_narrow_wall_heading_does_not_overlap(length: int) -> None:
    v = elevations.View("r1", "N", "w1", length, 2590)
    _, texts, _, _ = drawing(v, 30, "Р16. Кухня-гостиная, стена 4")
    assert overlaps(texts[:2], 30) == []
    assert text_box(texts[0], 30).bounds[2] <= length + 12 * 30


def test_threshold_at_doors_outside_the_work_zone() -> None:
    """Прихожая сложной формы и ванная: дверь в остатке прихожей, стык всё равно отмечен."""
    ctx, plans = real("vector-04")
    m, d = ctx.model, ctx.design
    hall = next(p for p in plans.values() if p.room.type == "hallway")
    bath = next(p for p in plans.values() if p.room.type == "bathroom")
    main = {f.room_id: f for f in d.floors if f.zone != "kitchen_work"}
    assert main[hall.room.id].material != main[bath.room.id].material
    text = f"{main[hall.room.id].threshold} {main[bath.room.id].threshold}"
    pair = {hall.room.id: bath.room.name, bath.room.id: hall.room.name}
    assert any(f"стык с «{n}»" in (main[r].threshold or "") for r, n in pair.items()), text
    # на листе 14 столько же линий, сколько стыков в ведомости, каждая во всю ширину проёма
    lines = surfaces._thresholds(ctx, plans)
    joints = sum((f.threshold or "").count("стык с") for f in d.floors)
    assert len(lines) == joints
    door = next(o for o in m.openings if o.id == "o10")
    w = next(w for w in m.walls if w.id == door.wall_id)
    a, b = along(w, door.offset), along(w, door.offset + door.width)
    cut = LineString([a, b]).buffer(w.thickness / 2 + 5, cap_style="flat")
    assert [
        ln
        for ln in lines
        if cut.buffer(2).contains(LineString([ln.a, ln.b]))
        and hypot(ln.b[0] - ln.a[0], ln.b[1] - ln.a[1]) > door.width / 2
    ]
