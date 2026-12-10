import json
from pathlib import Path

import pytest
import yaml

from app.domain.apartment.model import ApartmentModel
from app.domain.brief import realism, tz
from app.domain.brief.normalize import normalize
from app.domain.brief.profile_patch import apply_patch
from app.domain.brief.state import plan_vars

ROOT = Path(__file__).parents[3] / "packages"
FAM = {
    f["id"]: f
    for f in yaml.safe_load((ROOT / "brief/fixtures/families.yaml").read_text())["families"]
}
REQ = {
    "q_style_like": ["scandi"],
    "q_tier": "mid",
    "q_budget_furniture": "1_2m",
    "q_budget_finish": "unknown",
}


def model(slug: str) -> ApartmentModel:
    data = json.loads((ROOT / f"apartment-schema/fixtures/{slug}.json").read_text())
    return ApartmentModel.model_validate(data["model"])


def run(fam: str, slug: str, **extra):
    m = model(slug)
    plan = plan_vars(m)
    prof = normalize({**FAM[fam]["answers"], **REQ, **extra}, plan)
    return prof, m, plan, {c["id"]: c for c in realism.check(prof, m, plan)}


def test_acceptance_big_family_bedrooms():
    """SPEC 5.6: 2 взрослых + 3 детей (4, 9, 15) в двушке 54 м² получают конфликт по спальням."""
    _prof, _m, _plan, cs = run("big_family_2k", "demo-2k-54")
    c = cs["bedrooms"]
    assert c["level"] == "conflict"
    assert "жилых комнат в плане: 2" in c["text"]
    ids = [o["id"] for o in c["options"]]
    assert "kids_shared" in ids and ids[-1] == "designer" and 2 <= len(ids) <= 3


def test_resolution_changes_tz_text():
    prof, m, plan, cs = run("big_family_2k", "demo-2k-54")
    before = tz.to_text(tz.build(prof, []))
    opt = next(o for o in cs["bedrooms"]["options"] if o["id"] == "kids_shared")
    after_prof = apply_patch(prof, opt["patch"])
    after = tz.to_text(
        tz.build(after_prof, [{"title": cs["bedrooms"]["title"], "label": opt["label"]}])
    )
    assert after != before
    assert "Детям: общая" in after and "Одна детская на всех детей".lower() in after
    # после решения правило уже не видит проблемы с детскими
    left = realism.rule_bedrooms(after_prof, m, plan)
    assert left is None or "детская, детская" not in left["text"]


def test_single_in_studio_has_no_bedroom_conflict():
    _, _, _, cs = run("single_studio", "demo-studio-27")
    assert "bedrooms" not in cs and "crowding" not in cs


def test_open_kitchen_wants_separate():
    _, _, _, cs = run("single_studio", "demo-studio-27", q_kitchen_type="separate")
    assert "open_kitchen" in cs
    _, _, _, cs = run(
        "single_studio", "demo-studio-27", q_kitchen_type="separate", q_partitions="no"
    )
    assert "partition" not in [o["id"] for o in cs.get("open_kitchen", {"options": []})["options"]]


def test_crowding_and_small_bedroom_warnings():
    _prof, _m, _plan, cs = run("big_family_2k", "demo-studio-27")
    assert cs["crowding"]["level"] == "warning"


@pytest.mark.parametrize(
    ("tier", "budget", "fires"),
    [("premium", "500k_1m", True), ("budget", "1_2m", False), ("mid", "unknown", False)],
)
def test_furniture_budget(tier, budget, fires):
    _, _, _, cs = run("couple_euro2", "demo-euro2-44", q_tier=tier, q_budget_furniture=budget)
    assert ("furniture_budget" in cs) is fires


def test_washer_in_kitchen_far_from_riser():
    _, _, _, cs = run("couple_euro2", "demo-euro2-44", q_washer="kitchen")
    m = model("demo-euro2-44")
    d = realism._riser_distance(m, {"kitchen", "kitchen_living"})
    assert ("washer_kitchen" in cs) is (d is None or d > 3000)


def test_palette_size_rule_backend_guard():
    prof, m, plan, _ = run("single_studio", "demo-studio-27")
    prof["style"]["palette"] = ["#1", "#2", "#3", "#4", "#5", "#6"]
    c = realism.rule_palette_size(prof, m, plan)
    assert (
        c
        and apply_patch(prof, c["options"][0]["patch"])["style"]["palette"]
        == prof["style"]["palette"][:5]
    )


def test_every_conflict_has_designer_or_ok_and_short_options():
    for fam in FAM:
        for slug in ("demo-studio-27", "demo-2k-54", "demo-3k-68"):
            _, _, _, cs = run(fam, slug)
            for c in cs.values():
                assert 1 <= len(c["options"]) <= 3
                assert c["options"][-1]["id"] in ("designer", "ok")
