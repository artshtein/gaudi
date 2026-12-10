from tests.conftest import API, new_project, register, template_id

BIG_FAMILY = {
    "q_finish_state": "white_box",
    "q_people": [
        {"role": "adult", "age": 40},
        {"role": "adult", "age": 38},
        {"role": "child", "age": 4, "gender": "m"},
        {"role": "child", "age": 9, "gender": "f"},
        {"role": "child", "age": 15, "gender": "m"},
    ],
    "q_kids_rooms": "separate",
    "q_kitchen_type": "separate",
    "q_style_like": ["scandi"],
    "q_tier": "mid",
    "q_budget_furniture": "1_2m",
    "q_budget_finish": "unknown",
}


def ready_project(c, answers=BIG_FAMILY) -> str:
    pid = new_project(c)
    tid = template_id(c, "Двухкомнатная")
    c.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": tid})
    a = c.get(f"{API}/projects/{pid}/apartment").json()
    c.post(f"{API}/projects/{pid}/apartment/confirm", json={"base_version": a["version"]})
    c.patch(f"{API}/projects/{pid}/brief", json={"answers": answers})
    assert c.post(f"{API}/projects/{pid}/brief/complete").status_code == 200
    return pid


def test_tz_before_brief_is_409(client):
    register(client)
    pid = new_project(client)
    r = client.get(f"{API}/projects/{pid}/tz")
    assert r.status_code == 409 and r.json()["error"]["code"] == "brief_not_done"


def test_tz_acceptance_flow(client):
    register(client)
    pid = ready_project(client)
    t = client.get(f"{API}/projects/{pid}/tz").json()
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "tz_review"
    assert "bedrooms" in t["unresolved"]
    assert {s["id"] for s in t["sections"]} >= {"household", "spaces", "kitchen", "not_doing"}
    edit = {s["id"]: s["edit_block"] for s in t["sections"]}
    assert edit["kitchen"] == "b6_kitchen" and edit["not_doing"] is None

    r = client.post(f"{API}/projects/{pid}/tz/confirm")
    assert r.status_code == 422 and "bedrooms" in r.json()["error"]["details"]["unresolved"]

    r = client.post(
        f"{API}/projects/{pid}/tz/resolve", json={"conflict_id": "bedrooms", "option_id": "nope"}
    )
    assert r.status_code == 422

    before = t["tz_text"]
    for c in t["conflicts"]:
        if c["level"] == "conflict":
            opt = "kids_shared" if c["id"] == "bedrooms" else c["options"][-1]["id"]
            t = client.post(
                f"{API}/projects/{pid}/tz/resolve", json={"conflict_id": c["id"], "option_id": opt}
            ).json()
    assert t["tz_text"] != before and "Одна детская на всех детей".lower() in t["tz_text"]
    assert t["unresolved"] == []

    t = client.post(f"{API}/projects/{pid}/tz/confirm").json()
    assert t["confirmed"] is True
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "tz_confirmed"

    # SPEC: изменение ответа в анкете после подтверждения ТЗ сбрасывает подтверждение
    client.patch(f"{API}/projects/{pid}/brief", json={"answers": {"q_guests": "rare"}})
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "brief_in_progress"
    client.post(f"{API}/projects/{pid}/brief/complete")
    t = client.get(f"{API}/projects/{pid}/tz").json()
    assert t["confirmed"] is False
    # решение по спальням сохранилось в новой версии профиля
    assert next(c for c in t["conflicts"] if c["id"] == "bedrooms")["chosen"] == "kids_shared"


def test_tz_stranger_404(client, make_client):
    register(client)
    pid = ready_project(client)
    other = make_client()
    register(other, email="boris@example.com", name="Борис")
    assert other.get(f"{API}/projects/{pid}/tz").status_code == 404
    body = {"conflict_id": "bedrooms", "option_id": "designer"}
    assert other.post(f"{API}/projects/{pid}/tz/resolve", json=body).status_code == 404
    assert other.post(f"{API}/projects/{pid}/tz/confirm").status_code == 404
