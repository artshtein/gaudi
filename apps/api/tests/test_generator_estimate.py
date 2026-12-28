"""Ориентировочная смета, лист 33 (D-090)."""

import pytest

from app.generator import catalog, estimate
from app.generator.design import (
    DesignModel,
    Furniture,
    Kitchen,
    KitchenModule,
    Light,
    Point,
    Size3,
    empty_design,
)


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
        assert key.startswith("_") or key in known | {"dining_table", "chair"}, key
        assert e["source"] and all(s in data["sources"] for s in e["source"]), key
        forms = ("samples", "range", "per_m", "parts", "by_tier", "per_m_tiers")
        assert sum(k in e for k in forms) == 1, key
        links = [*e.get("parts", []), *e.get("by_tier", {}).values()]
        assert all(k in data["prices"] for k in links), key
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


def _kitchen(*modules: tuple[str, int]) -> DesignModel:
    d = _design(_f(1, "kitchen_base"))
    run = [KitchenModule(module=m, w=w, wall="w1", offset=0) for m, w in modules]
    d.kitchen = Kitchen(layout="linear", run=run)
    return d


def test_kitchen_priced_by_length_and_premium_is_open() -> None:
    est = estimate.build(_kitchen(("fridge", 600), ("sink", 600), ("base", 1400)), {"r": "Кухня"})
    line = next(ln for ln in est.lines if ln.key == "kitchen")
    assert line.prices["budget"] == (80_000, 120_000)  # холодильник стоит отдельно, 2 м шкафов
    assert line.prices["mid"] == (156_000, 234_000)  # холодильник в пенале, 2,6 м
    assert line.prices["premium"] == (234_000, None)
    total = est.furniture["premium"]
    assert total.open and total.lo == total.hi == 234_000
    assert estimate.span(line.prices["premium"]) == "от 234 тыс. ₽"
    assert est.furniture["mid"].open is False


def test_kitchen_without_length_stays_unpriced() -> None:
    est = estimate.build(_design(_f(1, "kitchen_base")), {"r": "Кухня"})
    assert est.furniture["mid"].missing == ["кухонный гарнитур"]


def test_open_total_never_promises_to_fit_budget() -> None:
    est = estimate.Estimate([], {"premium": estimate.Total(300_000, 300_000, [], True)}, {})
    text = estimate.verdict(est, {"tier": "premium", "furniture": "to_500k"})
    assert "может не хватить" in text and "от 300 тыс. ₽" in text


def test_parts_are_summed() -> None:
    for t in estimate.TIERS:
        got = estimate.unit_price("kitchen_sink", t)
        a, b = estimate.unit_price("_sink", t), estimate.unit_price("_faucet", t)
        assert got and a and b and got[0] == pytest.approx(a[0] + b[0], abs=1500)


def test_each_tier_can_have_its_own_list() -> None:
    assert estimate.unit_price("kitchen_dishwasher", "budget") == estimate.unit_price(
        "_dishwasher_45", "budget"
    )
    for key in ("kitchen_dishwasher", "kitchen_fridge"):
        lows = [p[0] for t in estimate.TIERS if (p := estimate.unit_price(key, t))]
        assert len(lows) == 3 and lows == sorted(lows), key


def test_strip_counts_length_once() -> None:
    d = _kitchen(("fridge", 600), ("sink", 1000), ("base", 1000))
    d.electric.lights = [
        Light(id=f"l{i}", room_id="r", kind="led_strip", position=Point(x=0, y=0)) for i in (1, 2)
    ]
    est = estimate.build(d, {"r": "Кухня"})
    line = next(ln for ln in est.lines if ln.key == "led_strip")
    assert line.prices["mid"] == estimate.unit_price("led_strip", "mid", 2000)
