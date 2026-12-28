"""Стенки внутри помещения: место под ними и замкнутый ими короб заняты (D-110)."""

import pytest
from shapely.geometry import box
from shapely.ops import unary_union

from app.domain.apartment.builder import build
from app.domain.apartment.geometry import recompute
from app.domain.apartment.model import ApartmentModel
from app.generator import checks, furnish
from app.generator.analyze import analyze
from app.generator.cases import _templates, case_of
from app.generator.checks import footprint
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.geom import Rect
from app.generator.inside import TOUCH_MM, WALL_KIND, bodies
from tests.test_generator_workzone import NO_LLM, plan_model


def flat(*inner: tuple[int, int, int, int]) -> ApartmentModel:
    """Прихожая 4000×3000 по осям со стенами 100 мм, внутри стенки (x0, y0, x1, y1) по осям."""
    pts = [(0, 0), (4000, 0), (4000, 3000), (0, 3000)]
    lines = [(*a, *b) for a, b in zip(pts, [*pts[1:], pts[0]], strict=True)] + list(inner)
    return ApartmentModel.model_validate(
        {
            "walls": [
                {
                    "id": f"w{i}",
                    "start": {"x": a, "y": b},
                    "end": {"x": c, "y": d},
                    "thickness": 100,
                    "kind": "partition",
                }
                for i, (a, b, c, d) in enumerate(lines)
            ],
            "openings": [],
            "rooms": [
                {
                    "id": "r",
                    "name": "Прихожая",
                    "type": "hallway",
                    "polygon": [{"x": x, "y": y} for x, y in pts],
                }
            ],
        }
    )


def taken(m: ApartmentModel) -> list[Rect]:
    p = analyze(m)["r"]
    return [r for r, k in zip(p.obstacles, p.obstacle_kinds, strict=True) if k == WALL_KIND]


def area(rects: list[Rect]) -> float:
    return float(unary_union([box(r.x0, r.y0, r.x1, r.y1) for r in rects]).area)


def test_empty_room_has_no_wall_obstacles() -> None:
    assert taken(flat()) == []


def test_closed_shaft_is_taken_whole() -> None:
    # короб в правом нижнем углу: стенки по x=3000 и y=2000, внутри пусто
    got = taken(flat((3000, 2000, 3000, 3000), (3000, 2000, 4000, 2000)))
    assert got == [Rect(2950, 1950, 3950, 2950)]


def test_open_niche_takes_only_its_walls() -> None:
    got = taken(flat((3000, 2000, 3000, 3000)))
    assert got == [Rect(2950, 1950, 3050, 2950)]


def test_slanted_wall_inside_is_covered() -> None:
    m = flat((1000, 1000, 2000, 2000))
    got = taken(m)
    cover = unary_union([box(r.x0, r.y0, r.x1, r.y1) for r in got])
    # между прямоугольниками остаются только щели округления до пары мм
    left = bodies(m)["w4"].difference(cover).buffer(-TOUCH_MM / 2, join_style="mitre")
    assert left.is_empty
    assert area(got) < 0.4 * 1000 * 1000, "косая стенка не занимает весь свой габарит"


def test_demo_plans_have_no_walls_inside() -> None:
    for slug, t in _templates().items():
        for p in analyze(recompute(build(t))).values():
            assert WALL_KIND not in p.obstacle_kinds, (slug, p.room.name)


@pytest.mark.parametrize("name", ["vector-01", "vector-04"])
def test_furniture_never_crosses_a_wall(name: str) -> None:
    ctx = make_context(
        case_of(plan_model(name), name, "family_2kids_cat"), empty_design("case", 1, 1, "")
    )
    res = furnish.run(ctx, NO_LLM)
    solid = unary_union(list(bodies(ctx.model).values()))
    assert ctx.design.furniture
    for f in ctx.design.furniture:
        r = footprint(f)
        core = box(r.x0, r.y0, r.x1, r.y1).buffer(-TOUCH_MM, join_style="mitre")
        assert core.intersection(solid).area == 0, (f.id, f.type, "сквозь стену")
    assert not [v for v in checks.hard(ctx.design, res.plans, ctx) if v.code in ("H1", "H3")]
