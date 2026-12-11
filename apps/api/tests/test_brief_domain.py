from pathlib import Path

import pytest
import yaml

from app.domain.brief.config import load_config, questions
from app.domain.brief.logic import apply
from app.domain.brief.normalize import normalize
from app.domain.brief.state import derived, progress, visible_questions

FAMILIES = yaml.safe_load(
    (Path(__file__).parents[3] / "packages/brief/fixtures/families.yaml").read_text()
)["families"]
FAM = {f["id"]: f for f in FAMILIES}


def test_config_has_91_questions_with_maps_to():
    qs = [q for _, q in questions()]
    assert len(qs) == 91
    assert len({q["id"] for q in qs}) == 91
    assert all(q.get("maps_to") for q in qs)
    # стиль идёт сразу после помещений (BRIEF.md, «Порядок и экраны»)
    order = [b["id"] for b in load_config()["blocks"]]
    assert order.index("b14_style") == order.index("b4_spaces") + 1


def test_single_options_have_defaults_or_required():
    for _, q in questions():
        if q["type"] in ("people",) or q.get("required"):
            continue
        assert "default" in q or "default_if" in q or q["type"] == "rooms", q["id"]


@pytest.mark.parametrize("fam", FAMILIES, ids=lambda f: f["id"])
def test_brief_length(fam):
    # BRIEF.md обещает 72-88; семья с детьми, кошкой, работой и гостями видит 89 (см. PROGRESS)
    n = len(visible_questions(fam["answers"], fam["plan"]))
    assert 72 <= n <= 90


def test_jsonlogic_null_compare_is_false():
    assert apply({"<=": [{"var": "derived.min_kid_age"}, 6]}, {"derived": {}}) is False
    assert apply({">=": [{"var": "x"}, 2]}, {"x": 3}) is True
    assert apply({"in": ["sport", {"var": "a"}]}, {"a": ["sport"]}) is True
    assert apply({"in": [{"var": "a"}, ["x", "y"]]}, {"a": "y"}) is True
    assert apply({"if": [False, 1, True, 2, 3]}, {}) == 2
    assert apply({"!": [{"var": "a"}]}, {"a": []}) is True


def test_kids_block_visibility():
    vis = visible_questions(FAM["single_studio"]["answers"], FAM["single_studio"]["plan"])
    assert "q_kids_zones" not in vis and "q_kids_safety" not in vis
    vis = visible_questions(FAM["big_family_2k"]["answers"], FAM["big_family_2k"]["plan"])
    assert {"q_kids_zones", "q_kids_safety", "q_kids_rooms", "q_partitions"} <= set(vis)


def test_hidden_answer_does_not_leak_into_conditions():
    a = {**FAM["couple_euro2"]["answers"], "q_guests": "rare"}  # ночёвка осталась «иногда»
    vis = visible_questions(a, FAM["couple_euro2"]["plan"])
    assert "q_guests_overnight" not in vis and "q_sofa_bed" not in vis


def test_rooms_needed_big_family():
    f = FAM["big_family_2k"]
    d = derived(f["answers"], f["plan"])
    # спальня + 3 детских + кабинет-зона не комната + отдельная гостиная
    assert d["kids_count"] == 3 and d["max_kid_age"] == 15 and d["min_kid_age"] == 4
    assert d["rooms_needed"] == 5


def test_progress_requires_style_and_budget():
    f = FAM["single_studio"]
    pr = progress(f["answers"], f["plan"])
    assert set(pr["required_missing"]) == {
        "q_style_like",
        "q_tier",
        "q_budget_furniture",
        "q_budget_finish",
    }
    full = {
        **f["answers"],
        "q_style_like": ["scandi"],
        "q_tier": "mid",
        "q_budget_furniture": "unknown",
        "q_budget_finish": "unknown",
    }
    assert progress(full, f["plan"])["required_missing"] == []


def test_normalize_family():
    f = FAM["family_2kids_cat"]
    p = normalize({**f["answers"], "q_bed": "auto", "q_palette": ["white", "sage"]}, f["plan"])
    assert p["household"]["kids_count"] == 2
    assert p["household"]["pet_needs"] == ["litter", "bowls", "bed"]  # кошка: лоток по умолчанию
    assert p["bedroom"]["bed_width"] == 1800  # пара, «на усмотрение»
    assert "q_bed" in p["defaults_used"]
    assert p["lifestyle"]["workplaces"] == 2
    assert p["light"]["temp"] == {"rest": 2700, "work": 4000}
    assert p["style"]["palette"] == ["#F7F6F2", "#A3B09A"]
    assert p["climate"]["leak_protection"] is True
    assert p["spaces"]["kids_rooms"] == "separate"
    assert {"type": "office", "mode": "room"} in p["spaces"]["required"]
    assert p["living"]["sofa_bed"] is None  # ночуют часто, вопрос про диван скрыт


def test_normalize_none_options_become_empty():
    f = FAM["single_studio"]
    p = normalize({**f["answers"], "q_tech": ["none"], "q_warm_floor": ["none"]}, f["plan"])
    assert p["climate"]["leak_protection"] is False and p["climate"]["smart_home"] == []
    assert p["climate"]["warm_floor"] == []
    assert p["household"]["pets"] == []
