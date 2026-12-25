"""Ориентировочная смета, лист 33 (D-090)."""

import pytest

from app.generator import catalog, estimate
from app.generator.design import DesignModel, Furniture, Point, Size3, empty_design


def _f(i: int, t: str, w: int = 600) -> Furniture:
    return Furniture(
        id=f"f{i}", type=t, room_id="r", position=Point(x=0, y=0), size=Size3(w=w, d=600, h=850)
    )


def _design(*items: Furniture) -> DesignModel:
    d = empty_design("o1", apartment_version=1, profile_version=1, concept_slug="x")
    d.furniture = list(items)
    return d


def test_prices_have_sources_and_known_keys() -> None:
    data = estimate.load()
    known = set(catalog.load()["furniture"]) | set(catalog.load()["lights"])
    for key, e in data["prices"].items():
        assert key in known | {"dining_table", "chair"}, key
        assert e["source"] and all(s in data["sources"] for s in e["source"]), key
        assert sum(k in e for k in ("samples", "range", "per_m")) == 1, key
    assert all(s["url"].startswith("https://") for s in data["sources"].values())


def test_tiers_grow_and_stay_within_seen_prices() -> None:
    for key, e in estimate.load()["prices"].items():
        if "samples" not in e or "only" in e:
            continue
        spans = [estimate.unit_price(key, t) for t in estimate.TIERS]
        flat = [v for s in spans if s for v in s]
        assert len(flat) == 6 and flat == sorted(flat), key
        assert min(e["samples"]) * 0.9 <= flat[0] and flat[-1] <= max(e["samples"]) * 1.1, key


def test_wardrobe_by_width_and_dining_by_chairs() -> None:
    one, two = (estimate.unit_price("wardrobe", "mid", w) for w in (1000, 2000))
    assert one and two and two[0] == pytest.approx(one[0] * 2, abs=2000)
    assert estimate.unit_price("wardrobe", "mid") is None  # без ширины цену не выдумываем
    d2, d6 = (estimate.unit_price(k, "mid") for k in ("dining_2", "dining_6"))
    assert d2 and d6 and d6[0] > d2[0]


def test_missing_price_is_named_and_not_summed() -> None:
    est = estimate.build(
        _design(_f(1, "bedside"), _f(2, "bedside"), _f(3, "cot")), {"r": "Спальня"}
    )
    one = estimate.unit_price("bedside", "mid")
    assert one and est.furniture["mid"].lo == one[0] * 2
    assert est.furniture["mid"].missing == ["детская кроватка"]
    assert est.unpriced({"budget": {"tier": "mid"}}) == ["детская кроватка"]


def test_plumbing_is_separate_from_furniture_budget() -> None:
    est = estimate.build(_design(_f(1, "bath"), _f(2, "sofa_3")), {"r": "Комната"})
    assert est.plumbing["mid"].lo == 6000
    sofa = estimate.unit_price("sofa_3", "mid")
    assert sofa and est.furniture["mid"].hi == sofa[1]


@pytest.mark.parametrize(
    ("lo", "hi", "missing", "want"),
    [
        (600_000, 700_000, ["кухня"], "уже выше бюджета"),
        (400_000, 700_000, [], "может не хватить"),
        (200_000, 300_000, ["кухня"], "остаётся от 200 тыс. ₽ до 300 тыс. ₽"),
        (200_000, 300_000, [], "укладывается"),
    ],
)
def test_verdict(lo: int, hi: int, missing: list[str], want: str) -> None:
    t = estimate.Total(lo, hi, missing)
    est = estimate.Estimate([], {"mid": t}, {})
    assert want in estimate.verdict(est, {"tier": "mid", "furniture": "to_500k"})
    assert estimate.verdict(est, {"tier": "mid", "furniture": "unknown"}) == ""


def test_money() -> None:
    assert estimate.span((22_000, 45_000)) == "22-45 тыс. ₽"
    assert estimate.span((8_000, 12_000)) == "8 000 ₽ - 12 тыс. ₽"
    assert estimate.span((900_000, 1_250_000)) == "900 тыс. ₽ - 1,25 млн ₽"
    assert estimate.span(None) == "уточнить"


def test_kitchen_has_no_guessed_price() -> None:
    assert "kitchen" not in estimate.load()["prices"]  # длина гарнитура в источнике не названа
    assert estimate.load()["kitchen_reference"]["source"] in estimate.load()["sources"]
