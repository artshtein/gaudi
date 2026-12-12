"""Админка P1: пользователи и проекты (план docs/plans/2026-12-12-admin-p1.md, задача 1)."""

import uuid

from app.domain.brief.config import question_map
from app.domain.brief.display import answer_text
from tests.conftest import API, new_project, register
from tests.test_order_admin import staff
from tests.test_tz_api import ready_project

URLS = ["/admin/users", "/admin/projects", "/admin/projects/{pid}"]


def test_staff_only(client, make_client):
    register(client)
    pid = new_project(client)
    for u in URLS:
        assert client.get(API + u.format(pid=pid)).status_code == 403
    op = staff(make_client)
    assert op.get(f"{API}/admin/projects/{uuid.uuid4()}").status_code == 404
    assert op.get(f"{API}/admin/projects/not-a-uuid").status_code == 422


def test_users_search_and_counts(client, make_client):
    register(client, email="anna@example.com", name="Анна")
    new_project(client)
    new_project(client)
    other = make_client()
    register(other, email="boris_x@example.com", name="Борис")
    op = staff(make_client)
    rows = op.get(f"{API}/admin/users", params={"q": "ANNA"}).json()
    assert [(r["email"], r["projects"]) for r in rows] == [("anna@example.com", 2)]
    assert [r["name"] for r in op.get(f"{API}/admin/users", params={"q": "Бор"}).json()] == [
        "Борис"
    ]
    # % и _ это обычные символы, а не шаблон LIKE
    assert op.get(f"{API}/admin/users", params={"q": "%"}).json() == []
    assert [r["email"] for r in op.get(f"{API}/admin/users", params={"q": "s_x"}).json()] == [
        "boris_x@example.com"
    ]
    assert len(op.get(f"{API}/admin/users").json()) == 3  # с оператором


def test_projects_list_filters(client, make_client):
    register(client, email="anna@example.com")
    p1 = new_project(client)
    p2 = ready_project(client)
    op = staff(make_client)
    rows = op.get(f"{API}/admin/projects", params={"q": "anna@"}).json()
    assert {r["id"] for r in rows} == {p1, p2}
    row = next(r for r in rows if r["id"] == p2)
    assert row["owner_email"] == "anna@example.com" and row["status"] == "brief_done"
    assert (
        row["step"] == "ТЗ"
        and row["status_label"] == "Анкета заполнена"
        and row["archived"] is False
    )
    only = op.get(f"{API}/admin/projects", params={"status": "draft"}).json()
    assert [r["id"] for r in only] == [p1]
    uid = op.get(f"{API}/admin/users", params={"q": "anna"}).json()[0]["id"]
    assert len(op.get(f"{API}/admin/projects", params={"user_id": uid}).json()) == 2
    assert op.get(f"{API}/admin/projects", params={"status": "nope"}).status_code == 422


def test_project_detail_empty(client, make_client):
    register(client)
    pid = new_project(client)
    d = staff(make_client).get(f"{API}/admin/projects/{pid}").json()
    assert d["brief"] is None and d["order"] is None and d["concept"] is None
    assert d["owner"]["email"] == "anna@example.com"
    assert [e["name"] for e in d["events"]] == ["project_created"]


def test_project_detail_brief_and_events(client, make_client):
    register(client)
    pid = ready_project(client)
    d = staff(make_client).get(f"{API}/admin/projects/{pid}").json()
    names = [e["name"] for e in d["events"]]
    assert names[0] == "project_created" and "brief_completed" in names
    ts = [e["ts"] for e in d["events"]]
    assert ts == sorted(ts)
    b = d["brief"]
    assert b["completed_at"] and b["answered"] >= 8 and b["total"] >= b["answered"]
    items = {i["question"]: i["answer"] for bl in b["blocks"] for i in bl["items"]}
    qm = question_map()
    assert items[qm["q_finish_state"]["text"]] == "White box, предчистовая отделка"
    assert items[qm["q_people"]["text"]].startswith("взрослый 40, взрослый 38, мальчик 4")
    assert all(bl["items"] for bl in b["blocks"])  # пустые блоки не показываем


def test_answer_text_shapes():
    qm = question_map()
    assert answer_text(qm["q_finish_state"], "nope") == "nope"
    multi = next(q for q in qm.values() if q["type"] == "multi")
    ids = [o["id"] for o in multi["options"][:2]]
    labels = [o["label"] for o in multi["options"][:2]]
    assert answer_text(multi, ids) == ", ".join(labels)
    scale = next(q for q in qm.values() if q["type"] == "scale")
    assert answer_text(scale, 3) == "3"
    rank = next(q for q in qm.values() if q["type"] == "rank")
    assert answer_text(rank, ["x"]) == "x"
    people = [{"role": "adult", "age": 40}, {"role": "child", "age": 4, "gender": "f"}]
    assert answer_text(qm["q_people"], people) == "взрослый 40, девочка 4"
    assert answer_text(qm["q_people"], [{"role": "elderly"}, "x"]) == "пожилой человек, x"
    rooms = next(q for q in qm.values() if q["type"] == "rooms")
    assert answer_text(rooms, [{"a": 1}]) == '[{"a":1}]'
    assert answer_text(multi, None) == ""
    assert answer_text(multi, {"weird": 1}) == '{"weird":1}'


def test_admin_labels_cover_all_statuses():
    from app.domain.project_status import ADMIN_LABELS, ProjectStatus

    assert set(ADMIN_LABELS) == set(ProjectStatus)


def test_broken_answers_do_not_crash(client, make_client):
    """Ответ не того типа (вопрос сменил тип в brief.yaml): деталь проекта отдаётся, ответ
    показан как есть (ревью задачи 1, minor 1)."""
    from app.db.base import session_scope
    from app.db.models import BriefAnswers

    qm = question_map()
    assert (
        answer_text(qm["q_people"], [{"role": "child", "gender": ["m"], "age": 3}]) == "ребёнок 3"
    )
    register(client)
    pid = ready_project(client)
    with session_scope() as db:
        row = db.query(BriefAnswers).filter_by(project_id=uuid.UUID(pid)).one()
        row.answers = {**row.answers, "q_people": "двое", "q_finish_state": ["x"]}
    r = staff(make_client).get(f"{API}/admin/projects/{pid}")
    assert r.status_code == 200
    items = {i["question"]: i["answer"] for bl in r.json()["brief"]["blocks"] for i in bl["items"]}
    assert items.get(qm["q_finish_state"]["text"]) == '["x"]'
