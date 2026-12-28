from app.cli import main as cli
from app.core import storage
from tests.conftest import API, new_project, register, template_id
from tests.test_plan_api import _pdf
from tests.test_tz_api import ready_project


def to_concept_selected(c, pid: str | None = None) -> tuple[str, str]:
    pid = pid or ready_project(c)
    t = c.get(f"{API}/projects/{pid}/tz").json()
    for x in t["conflicts"]:
        c.post(
            f"{API}/projects/{pid}/tz/resolve",
            json={"conflict_id": x["id"], "option_id": x["options"][-1]["id"]},
        )
    assert c.post(f"{API}/projects/{pid}/tz/confirm").status_code == 200
    slug = c.get(f"{API}/projects/{pid}/concepts").json()["offered"][0]["slug"]
    return pid, slug


def staff(make_client, email="operator@example.com"):
    c = make_client()
    register(c, email=email, name="Инженер")
    assert cli(["set-role", email, "operator"]) == 0
    return c


def test_finish_and_order_idempotent(client, make_client):
    register(client)
    pid, slug = to_concept_selected(client)
    r = client.get(f"{API}/projects/{pid}/finish")
    assert r.status_code == 409 and r.json()["error"]["code"] == "concept_not_selected"
    assert client.post(f"{API}/projects/{pid}/order").status_code == 409

    client.post(f"{API}/projects/{pid}/concepts/select", json={"slug": slug})
    f = client.get(f"{API}/projects/{pid}/finish").json()
    assert f["concept"]["slug"] == slug and f["order"] is None
    assert f["sheet_format"] == "A3" and f["total_area_m2"] > 0
    numbers = [s["number"] for s in f["sheets"]]
    assert numbers[0] == "1" and "32" in numbers and "4" not in numbers  # перегородки не разрешены
    assert f["sheets_total"] == 32  # 33 листа без плана перегородок
    assert any(h["title"] == "Кто живёт" for h in f["highlights"])

    first = client.post(f"{API}/projects/{pid}/order")
    second = client.post(f"{API}/projects/{pid}/order")
    assert first.status_code == 200 and first.json()["id"] == second.json()["id"]
    assert first.json()["stage"] == "preparing" and first.json()["pdf_url"] is None
    assert client.get(f"{API}/projects/{pid}").json()["step"]["route"] == "order"
    assert client.get(f"{API}/projects/{pid}/order").json()["id"] == first.json()["id"]
    assert client.get(f"{API}/projects/{pid}/finish").json()["order"]["id"] == first.json()["id"]
    # после заказа проект не меняется
    r = client.patch(f"{API}/projects/{pid}/brief", json={"answers": {"q_tier": "premium"}})
    assert r.status_code == 409

    other = make_client()
    register(other, email="boris@example.com", name="Борис")
    assert other.get(f"{API}/projects/{pid}/finish").status_code == 404
    assert other.post(f"{API}/projects/{pid}/order").status_code == 404
    assert other.get(f"{API}/projects/{pid}/order").status_code == 404

    op = staff(make_client)
    orders = op.get(f"{API}/admin/orders").json()
    assert len(orders) == 1 and orders[0]["concept_name"]
    oid = orders[0]["id"]
    r = op.get(f"{API}/admin/orders/{oid}/package")
    assert "attachment" in r.headers["content-disposition"]
    pkg = r.json()
    assert pkg["package_version"] == "1.0" and pkg["concept"]["slug"] == slug
    assert pkg["apartment"]["model"]["walls"] and pkg["tz_text"]
    assert pkg["brief_answers_raw"]["q_tier"] == "mid"
    assert {c["conflict_id"] for c in pkg["conflict_resolutions"]} >= {"bedrooms"}
    raw = r.text
    assert "anna@example.com" not in raw and "Анна" not in raw  # без ПДн клиента
    assert set(pkg["client"]) == {"user_id", "city"}

    assert op.patch(f"{API}/admin/orders/{oid}", json={"status": "zzz"}).status_code == 422
    assert (
        op.patch(f"{API}/admin/orders/{oid}", json={"status": "cancelled"}).json()["status"]
        == "cancelled"
    )
    assert len(op.get(f"{API}/admin/orders?status=cancelled").json()) == 1
    assert op.get(f"{API}/admin/orders?status=queued").json() == []


def test_order_needs_all_steps(client):
    register(client)
    pid = new_project(client)
    r = client.post(f"{API}/projects/{pid}/order")
    assert r.status_code == 409


def test_admin_only_for_staff(client, make_client):
    register(client)
    for path in ("plan-jobs", "templates", "orders", "measurer-requests"):
        r = client.get(f"{API}/admin/{path}")
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    anon = make_client()
    assert anon.get(f"{API}/admin/orders").status_code == 401
    assert cli(["set-role", "nobody@example.com", "admin"]) == 1


def test_operator_plan_queue(client, make_client, s3):
    register(client)
    pid = new_project(client)
    up = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "plan.pdf", "content_type": "application/pdf", "size": 1000},
    ).json()
    storage.put_bytes(up["file_key"], _pdf(1), "application/pdf")
    client.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": up["file_key"]})

    op = staff(make_client)
    jobs = op.get(f"{API}/admin/plan-jobs").json()
    assert len(jobs) == 1 and jobs[0]["project_id"] == pid and not jobs[0]["has_apartment"]
    jid = jobs[0]["id"]
    a = op.post(f"{API}/admin/plan-jobs/{jid}/take").json()
    assert a["author"] == "operator" and a["underlay_url"]
    assert not client.get(f"{API}/projects/{pid}/plan").json()["has_apartment"]  # инженер рисует
    again = op.post(f"{API}/admin/plan-jobs/{jid}/take").json()
    assert again["version"] == a["version"]  # повторный take не плодит версии

    r = op.post(f"{API}/admin/plan-jobs/{jid}/done")
    assert r.status_code == 422  # пустой план вернуть нельзя

    model = op.get(f"{API}/templates/{template_id(op)}").json()["model"]
    model["meta"]["underlay"] = a["model"]["meta"]["underlay"]
    v = op.post(f"{API}/admin/projects/{pid}/apartment/validate", json={"model": model}).json()
    assert v["total_area_m2"] > 0
    saved = op.put(
        f"{API}/admin/projects/{pid}/apartment", json={"model": model, "base_version": a["version"]}
    )
    assert saved.status_code == 200, saved.text
    assert op.post(f"{API}/admin/plan-jobs/{jid}/done").json()["status"] == "done"
    assert op.get(f"{API}/admin/plan-jobs").json() == []
    assert len(op.get(f"{API}/admin/plan-jobs?status=done").json()) == 1

    assert client.get(f"{API}/projects/{pid}/plan").json()["has_apartment"]
    p = client.get(f"{API}/projects/{pid}").json()
    assert p["status"] == "plan_review" and p["step"]["route"] == "plan/review"
    mine = client.get(f"{API}/projects/{pid}/apartment").json()
    assert mine["author"] == "operator" and mine["model"]["walls"]
    r = client.post(
        f"{API}/projects/{pid}/apartment/confirm", json={"base_version": mine["version"]}
    )
    assert r.status_code == 200

    # шаблон из этого плана: сначала скрыт, после публикации виден клиентам
    t = op.post(
        f"{API}/admin/templates",
        json={
            "source_project_id": pid,
            "city": "spb",
            "developer": "Тест-Девелопер",
            "complex_name": "ЖК Проверочный",
            "building": "к. 2",
        },
    )
    assert t.status_code == 201, t.text
    t = t.json()
    assert not t["published"] and t["rooms_count"] == 2 and t["area_m2"] > 0
    names = lambda c: [x["complex_name"] for x in c.get(f"{API}/templates").json()]  # noqa: E731
    assert "ЖК Проверочный" not in names(client)
    r = op.patch(f"{API}/admin/templates/{t['id']}", json={"published": True, "series": "П-44"})
    assert r.json()["published"] and r.json()["series"] == "П-44"
    assert "ЖК Проверочный" in names(client)
    tpl = client.get(f"{API}/templates/{t['id']}").json()
    assert tpl["model"]["meta"].get("underlay") is None  # подложка клиента не утекла
    assert any(x["id"] == t["id"] for x in op.get(f"{API}/admin/templates").json())

    # чужой клиент не может ни очередь, ни правку
    assert (
        client.put(
            f"{API}/admin/projects/{pid}/apartment", json={"model": model, "base_version": 1}
        ).status_code
        == 403
    )


def test_measurer_requests_admin(client, make_client):
    register(client)
    pid = new_project(client)
    client.post(
        f"{API}/projects/{pid}/measurer-request",
        json={"phone": "+70000000000", "address": "Тестовая, 1", "preferred_time": "вечер"},
    )
    op = staff(make_client)
    rows = op.get(f"{API}/admin/measurer-requests").json()
    assert len(rows) == 1 and rows[0]["phone"] == "+70000000000" and rows[0]["status"] == "new"
    r = op.patch(f"{API}/admin/measurer-requests/{rows[0]['id']}", json={"status": "contacted"})
    assert r.json()["status"] == "contacted"
    assert op.get(f"{API}/admin/measurer-requests?status=new").json() == []
    bad = op.patch(f"{API}/admin/measurer-requests/{rows[0]['id']}", json={"status": "x"})
    assert bad.status_code == 422


def test_dev_staff_emails_only_outside_production(make_client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("DEV_STAFF_EMAILS", '["op@example.com", "prod@example.com"]')
    get_settings.cache_clear()
    try:
        c = make_client()
        assert register(c, email="op@example.com", name="Оператор")["role"] == "operator"
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("JWT_SECRET", "x" * 40)
        get_settings.cache_clear()
        assert register(make_client(), email="prod@example.com", name="Прод")["role"] == "client"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_sheets_with_partitions():
    from app.domain.sheets import sheets_for, sheets_total

    allowed = {"spaces": {"partitions_allowed": "yes"}}
    yes = sheets_for(allowed, partitions=True)
    assert "4" in [s["number"] for s in yes] and sheets_total(yes) == 33
    # разрешения мало: пока перегородки в проекте нет, лист не обещаем (D-091)
    assert "4" not in [s["number"] for s in sheets_for(allowed)]
    only_furniture = {"spaces": {"partitions_allowed": "furniture_only"}}
    assert "4" not in [s["number"] for s in sheets_for(only_furniture, partitions=True)]
