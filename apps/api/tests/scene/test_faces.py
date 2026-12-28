"""Отделка стен в 3D у комнат сложной формы: по тем же граням, что ведомость (D-105, D-108)."""

from math import cos, radians, sin

import pytest
from shapely.geometry import Polygon

from app.domain.apartment.model import Wall
from app.generator.design import Ceiling, Furniture, Point, Size3
from app.generator.faces import Face
from app.generator.finish import NO_FLOOR
from app.generator.plan.measure import opening_rect
from app.scene.axo import axo
from app.scene.build import build_scene
from app.scene.model import Box
from tests.scene.test_build import _finish, _footprints
from tests.test_generator_faces import ELL, SLANT, design, finished, real, room

H = 2700


def level_design(**kw):
    """Потолок помещения на высоте стен сцены: площадь панелей сравнима с ведомостью."""
    return design(ceilings=[Ceiling(room_id="r1", type="paint", level_mm=H)], **kw)


def area(ps: list[Box]) -> float:
    return sum(max(p.w, p.d) * p.h for p in ps) / 1e6


def clash(p: Box, b: Box) -> float:
    """Глубина нахлёста коробок на плане, мм (площадь на длину панели)."""
    if min(p.y0 + p.h, b.y0 + b.h) <= max(p.y0, b.y0):
        return 0
    return _footprints([p]).intersection(_footprints([b])).area / max(p.w, p.d)


def on_face(p: Box, f: Face) -> bool:
    t, d = f.t_of((p.x, p.z)), f.d_of((p.x, p.z))
    a = radians(p.yaw / 100)
    u = (cos(a), sin(a)) if p.w > p.d else (-sin(a), cos(a))
    same = abs(u[0] * f.u[1] - u[1] * f.u[0]) < 1e-3
    return same and 0 < d <= 10 and 0 <= t <= f.length


@pytest.mark.parametrize(
    ("shape", "openings"),
    [
        (ELL, [("door", "w4", 500, 900), ("window", "w0", 300, 1000)]),
        (SLANT, [("window", "w1", 2000, 1000), ("door", "w0", 500, 900)]),
    ],
)
def test_panels_repeat_the_ledger_of_a_complex_room(shape, openings) -> None:
    m = room(shape, openings=openings)
    d = level_design()
    plans = finished(m, d)
    s = build_scene(m, d)
    ps = _finish(s)
    # в углах панель уступает место соседней: до 15 мм с угла
    assert area(ps) == pytest.approx(sum(w.area_m2 for w in d.walls_finish), abs=0.25)
    for f in plans["r1"].faces:
        assert [p for p in ps if on_face(p, f)], f.wall_id
    assert all(any(on_face(p, f) for f in plans["r1"].faces) for p in ps)
    walls = {w.id: w for w in m.walls}
    for i, p in enumerate(ps):
        assert all(clash(p, q) < 0.01 for q in ps[i + 1 :])  # куски одной косой стены: округление
        assert all(clash(p, b) < 0.5 for b in s.boxes if b.kind == "wall")
        for o in m.openings:
            hole = opening_rect(walls[o.wall_id], o, extra=20)
            if p.y0 < o.sill_height + o.height and p.y0 + p.h > o.sill_height:
                assert _footprints([p]).intersection(hole).area < 30  # край проёма до 1 мм


def test_slanted_panel_goes_at_the_angle_of_its_wall() -> None:
    m = room(SLANT)
    d = level_design()
    finished(m, d)
    s = build_scene(m, d)
    wall = next(b for b in s.boxes if b.ref == "w1")
    (p,) = [p for p in _finish(s) if p.yaw]
    assert (p.yaw - wall.yaw) % 18000 in (0, 1, 17999)
    assert p.d == 10 and p.w > 5600 and p.h == H


def test_panel_follows_the_step_of_a_thicker_wall() -> None:
    """Две стены разной толщины по одной линии это одна грань, но панель лежит на каждой."""
    pts = [(0, 0), (2500, 0), (5000, 0), (5000, 4000), (2000, 4000), (2000, 1500), (0, 1500)]
    m = room(pts)
    m.walls[1].thickness = 180  # выступает внутрь на 40 мм дальше соседней
    d = level_design()
    plans = finished(m, d)
    assert len([f for f in plans["r1"].faces if f.side == "N"]) == 1
    s = build_scene(m, d)
    north = [p for p in _finish(s) if p.w > p.d and p.z < 200]
    assert sorted((p.z, p.x < 2500) for p in north) == [(55, True), (95, False)]


def test_accent_stays_on_its_wall_and_furniture_hides_panel() -> None:
    m = room(ELL)
    shelf = Furniture(
        id="f1",
        type="wardrobe",
        room_id="r1",
        position=Point(x=2050, y=50),
        size=Size3(w=1200, d=600, h=2400),
    )
    d = level_design(furniture=[shelf])
    finished(m, d)
    for w in d.walls_finish:
        if w.wall_id == "w1":
            w.zone = "accent"
    s = build_scene(m, d)
    ps = _finish(s)
    (accent,) = [p for p in ps if p.ref == "accent"]
    assert accent.x == 4945
    (body,) = [b for b in s.boxes if b.kind == "furniture"]
    assert all(clash(p, body) < 1e-6 for p in ps)


def test_same_wall_seen_twice_gets_both_panels() -> None:
    """Перегородка заходит в комнату и видна с двух сторон: участки различает Face.base."""
    stub = [(0, 0), (5000, 0), (5000, 4000), (2050, 4000), (2050, 2000), (1950, 2000)]
    m = room([*stub, (1950, 4000), (0, 4000)], no_wall=(3, 5))
    m.walls.append(
        Wall.model_validate(
            {
                "id": "mid",
                "start": {"x": 2000, "y": 2000},
                "end": {"x": 2000, "y": 4000},
                "thickness": 100,
            }
        )
    )
    d = level_design()
    plans = finished(m, d)
    twice = [f for f in plans["r1"].faces if "mid" in f.walls]
    assert len(twice) == 2
    ps = _finish(build_scene(m, d))
    for f in twice:
        (p,) = [p for p in ps if on_face(p, f)]
        assert p.d == pytest.approx(f.length, abs=25)


@pytest.mark.parametrize("name", ["vector-01", "vector-04"])
def test_real_plan_panels(name: str) -> None:
    ctx, plans = real(name)
    m, d = ctx.model, ctx.design
    s = build_scene(m, d)
    ps = _finish(s)
    walls = {w.id: w for w in m.walls}
    odd = [p for p in plans.values() if not p.is_rect and p.room.type not in NO_FLOOR]
    # каждая грань от полуметра, не занятая целиком мебелью, получила панель
    for plan in odd:
        for f in plan.faces:
            if f.length >= 500:
                assert [p for p in ps if on_face(p, f)], (plan.room.name, f.wall_id)
        zones = {w.zone for w in d.walls_finish if w.room_id == plan.room.id}
        mine = {p.ref for p in ps if any(on_face(p, f) for f in plan.faces)}
        assert zones <= mine, plan.room.name
    solid = [b for b in s.boxes if b.kind != "wall"]
    for p in (p for p in ps if any(on_face(p, f) for plan in odd for f in plan.faces)):
        assert all(p is b or clash(p, b) < 1e-6 for b in solid)
        assert all(clash(p, b) < 0.6 for b in s.boxes if b.kind == "wall")  # грань на 0,5 мм
        for o in m.openings:
            w = walls[o.wall_id]
            # панель соседней стены у двери в самом углу стоит рядом с проёмом, а не в нём
            across = any(on_face(p, f) and w.id not in f.walls for q in odd for f in q.faces)
            hole = opening_rect(w, o, extra=0 if across else 20)
            sill = o.sill_height if o.type == "window" else 0
            if p.y0 < sill + o.height and p.y0 + p.h > sill:
                assert _footprints([p]).intersection(hole).area < 30, (p, o.id)


def test_outer_wall_covers_the_panels_behind_it_on_the_sheet() -> None:
    """Лист 32: зритель снаружи, панели и мебель за наружной стеной поверх неё не ложатся,
    даже когда порядок коробок зациклен стенами, которые в узле заходят друг в друга."""
    ctx, _ = real("vector-04")
    faces = axo(build_scene(ctx.model, ctx.design), "sw")
    shapes = [Polygon(f.points) for f in faces]
    outer = [i for i, f in enumerate(faces) if f.ref in ("w2", "w4") and f.shade < 1]
    assert outer
    for i in outer:
        for j in range(i + 1, len(faces)):
            if faces[j].kind in ("finish", "furniture"):
                assert shapes[i].intersection(shapes[j]).area < 100, (faces[i].ref, faces[j].ref)
