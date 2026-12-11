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
