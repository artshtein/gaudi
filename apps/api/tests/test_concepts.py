from pathlib import Path

import yaml

from app.domain.concepts import pick, rank, score, with_collages
from tests.conftest import API, register
from tests.test_tz_api import ready_project

LIB = yaml.safe_load((Path(__file__).parents[3] / "packages/concepts/concepts.yaml").read_text())[
    "concepts"
]
STYLES = {
    "minimal",
    "scandi",
    "japandi",
    "modern",
    "neoclassic",
    "classic",
    "loft",
    "eco",
    "boho",
    "artdeco",
}


def profile(**style) -> dict:
    base = {
        "likes": [],
        "dislikes": [],
        "pairwise": [],
        "tone": "light",
        "detail_level": 2,
        "palette": [],
        "colors_excluded": [],
        "accents": "some",
        "materials": [],
    }
    return {"style": {**base, **style}, "budget": {"tier": "mid"}}


def test_library_30_concepts_10_styles():
    assert len(LIB) == 30
    assert {c["style"] for c in LIB} == STYLES
    assert all(sum(c["style"] == s for c in LIB) == 3 for s in STYLES)
    assert len({c["slug"] for c in LIB}) == 30
    for c in LIB:
        assert 4 <= len(c["palette"]) <= 6, c["slug"]
        assert all(x["hex"].startswith("#") and x["code"] for x in c["palette"])
        assert 300 <= len(c["description"]) <= 500, (c["slug"], len(c["description"]))
        assert "—" not in c["description"]
        assert set(c["materials"]) == {
            "floor",
            "walls",
            "kitchen_fronts",
            "backsplash",
            "bath_tile",
            "textile",
            "metal",
        }


def test_collages_have_callouts():
    c = with_collages(LIB[0])
    rooms = [x["room"] for x in c["collages"]]
    assert rooms == ["moodboard", "kitchen_living", "bedroom", "bathroom"]
    assert all(0 < k["x"] < 1 and k["label"] for x in c["collages"] for k in x["callouts"])
    for concept in LIB:
        for col in with_collages(concept)["collages"]:
            assert col["image"] == f"/concepts/{concept['slug']}/{col['room']}.jpg"
    empty = with_collages({**LIB[0], "images": {}})
    assert all(x["image"] is None for x in empty["collages"])
    pic = with_collages({**LIB[0], "images": {"bedroom": "/concepts/x/bedroom.jpg"}})
    assert [x["image"] for x in pic["collages"]] == [None, None, "/concepts/x/bedroom.jpg", None]


def test_dislikes_excluded_and_likes_first():
    ranked = rank(LIB, profile(likes=["scandi"], dislikes=["classic", "artdeco"]), {})
    styles = [r["style"] for r in ranked]
    assert "classic" not in styles and "artdeco" not in styles
    assert styles[0] == "scandi"
    assert "Вам нравится скандинавский стиль" in ranked[0]["why"]


def test_diversity_no_three_of_one_style():
    ranked = rank(LIB, profile(likes=["loft"]), {})
    first = pick(ranked, set())
    assert len(first) == 3 and sum(r["style"] == "loft" for r in first) <= 2
    second = pick(ranked, {r["slug"] for r in first})
    assert not {r["slug"] for r in first} & {r["slug"] for r in second}


def test_palette_and_excluded_colors_affect_score():
    c = next(x for x in LIB if x["slug"] == "scandi-green")
    base, _ = score(c, profile(), {})
    liked, why = score(c, profile(palette=["#2F4A3A"]), {})
    disliked, _ = score(c, profile(colors_excluded=["green"]), {"green": "#2F4A3A"})
    assert liked > base > disliked
    assert any("цвета" in w for w in why)


def test_concepts_api_rounds_and_select(client, make_client):
    register(client)
    pid = ready_project(client)
    r = client.get(f"{API}/projects/{pid}/concepts")
    assert r.status_code == 409  # ТЗ не подтверждено

    t = client.get(f"{API}/projects/{pid}/tz").json()
    for c in t["conflicts"]:
        if c["level"] == "conflict":
            body = {"conflict_id": c["id"], "option_id": c["options"][0]["id"]}
            client.post(f"{API}/projects/{pid}/tz/resolve", json=body)
    assert client.post(f"{API}/projects/{pid}/tz/confirm").status_code == 200

    first = client.get(f"{API}/projects/{pid}/concepts").json()
    assert first["round"] == 1 and first["rounds_left"] == 2 and len(first["offered"]) == 3
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "concept_selection"
    assert first["offered"][0]["style"] == "scandi"  # q_style_like = scandi
    again = client.get(f"{API}/projects/{pid}/concepts").json()
    assert [c["slug"] for c in again["offered"]] == [c["slug"] for c in first["offered"]]

    seen = {c["slug"] for c in first["offered"]}
    for n in (2, 3):
        r = client.post(f"{API}/projects/{pid}/concepts/more").json()
        assert r["round"] == n
        assert not seen & {c["slug"] for c in r["offered"]}
        seen |= {c["slug"] for c in r["offered"]}
    r = client.post(f"{API}/projects/{pid}/concepts/more")
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_more_rounds"

    bad = client.post(f"{API}/projects/{pid}/concepts/select", json={"slug": "nope"})
    assert bad.status_code == 422
    slug = first["offered"][1]["slug"]  # из первой тройки, даже после «ещё»
    r = client.post(f"{API}/projects/{pid}/concepts/select", json={"slug": slug}).json()
    assert r["chosen_slug"] == slug and r["chosen"]["slug"] == slug
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "concept_selected"

    other = make_client()
    register(other, email="boris@example.com", name="Борис")
    assert other.get(f"{API}/projects/{pid}/concepts").status_code == 404
    assert other.post(f"{API}/projects/{pid}/concepts/more").status_code == 404
    assert (
        other.post(f"{API}/projects/{pid}/concepts/select", json={"slug": slug}).status_code == 404
    )
