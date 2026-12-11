"""Каталог-заглушка и строки листа 29 (план G6, задача 2)."""

import re

from app.generator import catalog
from app.generator.design import DesignModel, Furniture, Point, Size3, empty_design


def minimal_design() -> DesignModel:
    return empty_design("o1", apartment_version=1, profile_version=1, concept_slug="scandi-warm")


def _f(i: int, t: str, w: int = 600, room: str = "r1") -> Furniture:
    return Furniture(
        id=f"f{i}", type=t, room_id=room, position=Point(x=0, y=0), size=Size3(w=w, d=600, h=850)
    )


def test_every_catalog_entry_has_three_tiers_and_no_numbers() -> None:
    data = catalog.load()
    for section in ("furniture", "lights"):
        for key, e in data[section].items():
            assert all(e.get(k) for k in ("name", "budget", "mid", "premium")), key
            for k in ("budget", "mid", "premium"):
                assert not re.search(r"\d", e[k]), f"{key}.{k}: число без источника"


def test_fill_and_unknown_type() -> None:
    d = minimal_design()
    d.furniture = [_f(1, "bed_double", 1600), _f(2, "spaceship")]
    catalog.fill(d)
    assert d.furniture[0].tiers.budget and d.furniture[0].tiers.premium
    assert d.furniture[1].tiers.mid == catalog.DASH  # нет в каталоге: прочерк, не падение
    rows = catalog.rows(d, {"r1": "Спальня"})
    unknown = next(r for r in rows if r.key == "spaceship")
    assert unknown.name == "spaceship" and unknown.budget == catalog.DASH


def test_same_items_one_row_kitchen_one_row() -> None:
    d = minimal_design()
    d.furniture = [
        _f(1, "bedside", 450),
        _f(2, "bedside", 450),
        _f(3, "kitchen_base", 600, "k"),
        _f(4, "kitchen_base", 400, "k"),
        _f(5, "kitchen_sink", 600, "k"),
    ]
    rows = catalog.rows(d, {"r1": "Спальня", "k": "Кухня"})
    bedside = [r for r in rows if r.key == "bedside"]
    assert len(bedside) == 1 and bedside[0].count == 2
    assert [r.key for r in rows].count("kitchen") == 1
    assert any(r.key == "kitchen_sink" for r in rows)  # техника отдельной строкой
