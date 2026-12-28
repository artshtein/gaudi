from tests.conftest import API, new_project, register, template_id

REQUIRED = {
    "q_finish_state": "white_box",
    "q_people": [{"role": "adult", "age": 30}],
    "q_style_like": ["scandi", "japandi"],
    "q_tier": "mid",
    "q_budget_furniture": "1_2m",
    "q_budget_finish": "unknown",
}


def _confirmed_project(c) -> str:
    pid = new_project(c)
    tid = template_id(c)
    assert c.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": tid}).is_success
    a = c.get(f"{API}/projects/{pid}/apartment").json()
    r = c.post(f"{API}/projects/{pid}/apartment/confirm", json={"base_version": a["version"]})
    assert r.status_code == 200, r.text
    return pid


def test_config_public_shape(client):
    cfg = client.get(f"{API}/brief/config").json()
    assert cfg["version"] == 2 and len(cfg["palette"]) == 24
    images = {s["id"]: s["image"] for s in cfg["styles"]}
    assert len(images) == 10 and all(images.values())
    questions = {q["id"]: q for b in cfg["blocks"] for q in b["questions"]}
    for key in ("q_style_like", "q_style_dislike"):
        assert {o["id"]: o["image"] for o in questions[key]["options"]} == images


def test_brief_flow_statuses_and_profile(client):
    register(client)
    pid = _confirmed_project(client)
    s = client.get(f"{API}/projects/{pid}/brief").json()
    assert s["plan"]["rooms_count"] == 2 and s["answered"] == 0

    r = client.patch(
        f"{API}/projects/{pid}/brief", json={"answers": {"q_finish_state": "white_box"}}
    )
    assert r.status_code == 200
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "brief_in_progress"

    r = client.post(f"{API}/projects/{pid}/brief/complete")
    assert r.status_code == 422
    assert "q_people" in r.json()["error"]["details"]["required_missing"]

    client.patch(f"{API}/projects/{pid}/brief", json={"answers": REQUIRED})
    r = client.post(f"{API}/projects/{pid}/brief/complete")
    assert r.status_code == 200, r.text
    assert r.json() == {"status": "brief_done", "next_route": "tz"}

    # правка после завершения возвращает на анкету
    client.patch(f"{API}/projects/{pid}/brief", json={"answers": {"q_guests": "rare"}})
    st = client.get(f"{API}/projects/{pid}/brief").json()
    assert st["completed_at"] is None
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "brief_in_progress"

    # null удаляет ответ
    client.patch(f"{API}/projects/{pid}/brief", json={"answers": {"q_guests": None}})
    assert "q_guests" not in client.get(f"{API}/projects/{pid}/brief").json()["answers"]


def test_brief_before_plan_keeps_plan_status(client):
    register(client)
    pid = new_project(client)
    client.patch(f"{API}/projects/{pid}/brief", json={"answers": REQUIRED})
    assert client.post(f"{API}/projects/{pid}/brief/complete").status_code == 200
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "draft"
    # план подтвердили позже: сразу на ТЗ
    tid = template_id(client)
    client.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": tid})
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    client.post(f"{API}/projects/{pid}/apartment/confirm", json={"base_version": a["version"]})
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "brief_done"


def test_invalid_answers(client):
    register(client)
    pid = new_project(client)
    bad = [
        {"q_nope": 1},
        {"q_finish_state": "castle"},
        {"q_finish_state": "auto"},  # обязательный
        {"q_style_like": ["scandi", "loft", "eco", "boho"]},  # больше 3
        {"q_privacy": 7},
        {"q_rooms": {"bedroom_parents": "castle"}},
        {"q_missed": "x" * 2001},
    ]
    for answers in bad:
        r = client.patch(f"{API}/projects/{pid}/brief", json={"answers": answers})
        assert r.status_code == 422, answers
    ok = client.patch(f"{API}/projects/{pid}/brief", json={"answers": {"q_floor": "auto"}})
    assert ok.status_code == 200


def test_child_without_age_is_draft(client):
    """Только что добавленный ребёнок без возраста не мешает сохранить остальные ответы, но
    завершить анкету с ним нельзя."""
    register(client)
    pid = new_project(client)
    url = f"{API}/projects/{pid}/brief"
    people = [{"role": "adult"}, {"role": "child", "age": None}]
    r = client.patch(url, json={"answers": {**REQUIRED, "q_people": people, "q_guests": "rare"}})
    assert r.status_code == 200 and r.json()["answers"]["q_guests"] == "rare"
    assert r.json()["required_missing"] == ["q_people"]
    r = client.post(f"{url}/complete")
    assert r.status_code == 422 and r.json()["error"]["details"]["required_missing"] == ["q_people"]
    people[1]["age"] = 0
    client.patch(url, json={"answers": {"q_people": people}})
    assert client.post(f"{url}/complete").status_code == 200


def test_stranger_gets_404(client, make_client):
    register(client)
    pid = new_project(client)
    other = make_client()
    register(other, email="boris@example.com", name="Борис")
    assert other.get(f"{API}/projects/{pid}/brief").status_code == 404
    r = other.patch(f"{API}/projects/{pid}/brief", json={"answers": {"q_floor": "auto"}})
    assert r.status_code == 404
    assert other.post(f"{API}/projects/{pid}/brief/complete").status_code == 404
