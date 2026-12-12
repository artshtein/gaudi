import pytest
from pydantic import ValidationError

from app.generator.design import GENERATOR_VERSION, DesignModel, Furniture, empty_design


def test_empty_design_roundtrip() -> None:
    d = empty_design("o1", apartment_version=3, profile_version=2, concept_slug="scandi-warm")
    assert d.generator.version == GENERATOR_VERSION
    assert d.furniture == [] and d.electric.sockets == []
    again = DesignModel.model_validate(d.model_dump(mode="json"))
    assert again == d


def test_coordinates_are_integer_mm() -> None:
    base = {
        "id": "f1",
        "type": "bed_double",
        "room_id": "r2",
        "rotation": 0,
        "size": {"w": 1600, "d": 2000, "h": 1000},
    }
    Furniture.model_validate({**base, "position": {"x": 1200, "y": 300}})
    with pytest.raises(ValidationError):
        Furniture.model_validate({**base, "position": {"x": 1.5, "y": 300}})


def test_extra_fields_rejected() -> None:
    d = empty_design("o1", 1, 1, "x").model_dump(mode="json")
    d["unexpected"] = 1
    with pytest.raises(ValidationError):
        DesignModel.model_validate(d)


def test_rotation_only_right_angles() -> None:
    with pytest.raises(ValidationError):
        Furniture.model_validate(
            {
                "id": "f1",
                "type": "sofa",
                "room_id": "r1",
                "position": {"x": 0, "y": 0},
                "rotation": 45,
                "size": {"w": 2000, "d": 900, "h": 800},
            }
        )


def test_g4_fields_validate() -> None:
    """Сантехника, полы, тёплый пол, плинтусы, потолки (план G4, задача 1)."""
    from app.generator.design import (
        Ceiling,
        Floor,
        Outlet,
        Plumbing,
        Point,
        Skirting,
        WarmFloor,
        empty_design,
    )

    d = empty_design("o", 1, 1, "c")
    d.plumbing.append(
        Plumbing(
            id="pl1",
            fixture="toilet",
            position=Point(x=0, y=0),
            outlet_h=230,
            room_id="r1",
            wall_id="w1",
            offset=400,
            outlets=[Outlet(kind="sewer", h=230, d_mm=110), Outlet(kind="cold", h=1000)],
        )
    )
    d.floors.append(Floor(room_id="r1", material="плитка", area_m2=3.5, zone="wet"))
    d.warm_floors.append(WarmFloor(room_id="r1", polygon=[Point(x=0, y=0)], area_m2=1.2))
    d.skirting.append(Skirting(wall_id="w1", type="МДФ", h=80, room_id="r1", length_mm=2400))
    d.ceilings.append(Ceiling(room_id="r1", type="stretch", level_mm=2590, curtain_niche=True))
    again = type(d).model_validate_json(d.model_dump_json())
    assert again == d


def test_g5_fields_validate() -> None:
    """Зоны отделки стен и развёртки (план G5, задача 1)."""
    from app.generator.design import Elevation, WallFinish, empty_design

    d = empty_design("o", 1, 1, "c")
    d.walls_finish.append(
        WallFinish(
            room_id="r1",
            wall_id="w1",
            material="плитка",
            area_m2=1.2,
            zone="backsplash",
            code="ОТ-2",
            a=300,
            b=2300,
            h0=900,
            h1=1500,
        )
    )
    d.elevations.append(
        Elevation(id="e1", room_id="r1", wall_id="w1", side="N", number="Р1", sheet="23", scale=25)
    )
    assert type(d).model_validate_json(d.model_dump_json()) == d
