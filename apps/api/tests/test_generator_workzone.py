"""Комнаты сложной формы (D-102): рабочая зона, открытые стороны, мебель в настоящих планах."""

import json
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box

from app.core.config import Settings
from app.domain.apartment.geometry import recompute
from app.domain.apartment.model import ApartmentModel
from app.generator import furnish
from app.generator.analyze import analyze
from app.generator.cases import case_of
from app.generator.checks import footprint
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.geom import Rect, local_to_world, world_to_local
from app.generator.place import ROTATION
from app.generator.plan.measure import room_inner
from app.generator.workzone import inscribed, open_spans, outline, way_in
from app.llm.client import LlmClient

DATASET = Path(__file__).parent / "recognition" / "dataset"
NO_LLM = LlmClient(Settings(llm_provider="none"))
ELL = Polygon([(0, 0), (5000, 0), (5000, 4000), (2000, 4000), (2000, 1500), (0, 1500)])


def plan_model(name: str) -> ApartmentModel:
    data = json.loads((DATASET / name / "expected.json").read_text())
    return recompute(ApartmentModel.model_validate(data.get("model", data)))


def test_rectangle_is_its_own_zone() -> None:
    assert inscribed(box(0, 0, 4000, 3000)) == Rect(0, 0, 4000, 3000)
    assert open_spans(box(0, 0, 4000, 3000), Rect(0, 0, 4000, 3000)) == {}


def test_l_shape_takes_the_big_part_and_marks_the_way_out() -> None:
    z = inscribed(ELL)
    assert z == Rect(2000, 0, 5000, 4000)
    spans = open_spans(ELL, z)
    assert list(spans) == ["W"]  # налево комната продолжается на 1500 мм
    ((a, b),) = spans["W"]
    assert (b - a, b) == (1500, 4000)


def test_slanted_wall_side_is_open() -> None:
    room = Polygon([(0, 0), (2900, 0), (2500, 5800), (0, 5800)])
    z = inscribed(room)
    assert z is not None and room.buffer(2).contains(box(z.x0, z.y0, z.x1, z.y1))
    assert z.area > 0.9 * room.area
    assert list(open_spans(room, z)) == ["E"]


def test_branchy_room_has_no_zone() -> None:
    # буквой П из узких коридоров: прямоугольник описал бы меньше половины
    legs = box(0, 0, 1000, 5000).union(box(6000, 0, 7000, 5000))
    assert inscribed(legs.union(box(0, 0, 7000, 1000))) is None


def test_way_in_is_nearest_open_part() -> None:
    z = Rect(2000, 0, 5000, 4000)
    side, a, b = way_in(z, {"W": [(2500, 4000)]}, (0, 700), 900) or ("", 0, 0)
    assert (side, b - a) == ("W", 900)
    assert local_to_world(z, "W", a, b, 0, 700).overlap(Rect(2000, 0, 2700, 1500)) == 900 * 700


def test_folded_contour_becomes_valid() -> None:
    # грань соседней стены толще на 50 мм, и контур на стыке сложился сам на себя
    folded = [(0, 0), (3000, 0), (3000, 4000), (900, 4000), (900, 3950), (950, 4000), (0, 4000)]
    assert not Polygon(folded).is_valid
    got = outline(folded)
    assert got.is_valid and got.area > 0.99 * 3000 * 4000


@pytest.mark.parametrize("name", ["vector-01", "vector-04"])
def test_real_plan_is_furnished(name: str) -> None:
    """На настоящих планах есть скосы и Г-образные комнаты: они не остаются пустыми."""
    m = plan_model(name)
    ctx = make_context(case_of(m, name, "family_2kids_cat"), empty_design("case", 1, 1, ""))
    res = furnish.run(ctx, NO_LLM)
    d = ctx.design
    odd = {rid for rid, p in res.plans.items() if not p.is_rect}
    assert odd & {f.room_id for f in d.furniture if f.type.startswith("kitchen_")}
    assert not [t for t in d.designer_todo if "мебель расставит дизайнер" in t]
    side_of = {v: k for k, v in ROTATION.items()}
    rooms = {r.id: r for r in ctx.model.rooms}
    for f in d.furniture:
        r, plan = footprint(f), res.plans[f.room_id]
        inner = outline(room_inner(ctx.model, rooms[f.room_id])).buffer(3)
        assert inner.contains(box(r.x0, r.y0, r.x1, r.y1)), (f.type, "за стеной")
        side = side_of[f.rotation]
        t0, t1, d0, _ = world_to_local(plan.rect, side, r)
        if d0 <= 1 and f.against_wall:
            for a, b in plan.open_spans.get(side, []):
                assert min(b, t1) - max(a, t0) <= 0, (f.type, "спиной к пустоте")


def test_untyped_rooms_do_not_break_generation() -> None:
    m = plan_model("vector-04")
    for r in m.rooms:
        r.type = "other"
    ctx = make_context(case_of(m, "x", "family_2kids_cat"), empty_design("case", 1, 1, ""))
    furnish.run(ctx, NO_LLM)
    assert any("зонирование не сложилось" in t for t in ctx.design.designer_todo)


def test_doors_beside_the_zone_keep_the_way_clear() -> None:
    plans = analyze(plan_model("vector-04"))
    hall = next(p for p in plans.values() if p.room.type == "hallway")
    assert not hall.is_rect and hall.open_spans and hall.door_zones


def test_step_between_walls_of_different_thickness_is_one_side() -> None:
    """Стены 190 и 100 мм на одной оси: грань сдвинута на 45 мм, дверь в тонкой не теряется."""
    m = plan_model("vector-04")
    bed = next(r for r in m.rooms if r.type == "bedroom")
    p = analyze(m)[bed.id]
    assert p.is_rect and not p.open_spans
    assert {g.kind for g in p.gaps} >= {"window"} and len(p.gaps) >= 2
