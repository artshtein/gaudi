from pathlib import Path

import pytest
import yaml

from app.domain.apartment.builder import build
from app.domain.apartment.geometry import (
    detect_rooms,
    inset_polygon,
    polygon_area_mm2,
    recompute,
    total_area_m2,
)
from app.domain.apartment.model import ApartmentModel, Point
from app.domain.apartment.validate import validate

DEMO = yaml.safe_load((Path(__file__).parents[3] / "packages/templates/demo.yaml").read_text())[
    "templates"
]


def test_inset_rectangle():
    inner = inset_polygon([(0, 0), (4000, 0), (4000, 3000), (0, 3000)], [100, 100, 100, 100])
    assert abs(abs(polygon_area_mm2(inner)) - 3800 * 2800) < 1


def test_inset_uneven_walls():
    inner = inset_polygon([(0, 0), (4000, 0), (4000, 3000), (0, 3000)], [150, 50, 100, 100])
    assert abs(abs(polygon_area_mm2(inner)) - (4000 - 150) * (3000 - 250)) < 1


@pytest.mark.parametrize("spec", DEMO, ids=[t["slug"] for t in DEMO])
def test_demo_templates_valid(spec):
    m = build(spec)
    assert [i for i in validate(m) if i.level == "error"] == []
    assert len(detect_rooms(m)) == len(m.rooms)
    assert all(r.area_m2 and r.area_m2 > 1 for r in m.rooms)
    assert m.meta.declared_area_m2 == total_area_m2(m)
    # окна стоят только на наружных стенах и у каждого радиатор
    walls = {w.id: w for w in m.walls}
    windows = [o for o in m.openings if o.type == "window"]
    assert windows and all(walls[o.wall_id].kind == "exterior" for o in windows)
    assert len([f for f in m.fixed if f.type == "radiator"]) == len(windows)


def test_moving_wall_changes_area():
    m = build(DEMO[3])
    bedroom = next(r for r in m.rooms if r.type == "bedroom")
    before = bedroom.area_m2
    # сдвигаем правую грань спальни на 100 мм вправо (как редактор двигает узлы)
    for p in bedroom.polygon:
        if p.x == 3400:
            p.x = 3500
    recompute(m)
    assert bedroom.area_m2 > before


def test_validation_errors():
    m = build(DEMO[3])
    interior = next(w for w in m.walls if w.kind == "partition")
    m.openings[0].wall_id = interior.id
    m.openings[1].width = 50000
    codes = {i.code for i in validate(m)}
    assert "window_interior" in codes
    assert "opening_outside" in codes


def test_rooms_overlap_detected():
    m = build(DEMO[3])
    m.rooms[1].polygon = [Point(x=x, y=y) for x, y in [(0, 0), (6800, 0), (6800, 4000), (0, 4000)]]
    assert "rooms_overlap" in {i.code for i in validate(m)}


def test_empty_model():
    assert [i.code for i in validate(ApartmentModel())] == ["no_walls"]
