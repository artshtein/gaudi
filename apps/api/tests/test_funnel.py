"""Воронка админки (план docs/plans/2026-12-12-admin-p1.md, задача 2)."""

from datetime import UTC, datetime, timedelta

from app.domain import funnel
from app.domain.brief.config import load_config
from tests.conftest import API, new_project, register
from tests.test_order_admin import staff
from tests.test_tz_api import ready_project

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def ev(pid: str, name: str, minutes: int) -> funnel.Ev:
    return funnel.Ev(pid, name, T0 + timedelta(minutes=minutes))


def test_step_times_median_p90_and_first_exit():
    events = [ev(f"p{i}", "project_created", 0) for i in range(10)]
    events += [ev(f"p{i}", "plan_confirmed", 10 * (i + 1)) for i in range(10)]
    # p0 переподтвердил план позже: шаг «План» считается до первого подтверждения
    events.append(ev("p0", "plan_confirmed", 500))
    # p1 дошёл до анкеты дважды: второе начало не ломает время
    events.append(ev("p1", "brief_completed", 30))
    steps = {s.title: s for s in funnel.step_times(events)}
    plan = steps["План"]
    assert plan.started == 10 and plan.done == 10
    assert plan.median_s == 55 * 60  # медиана 10..100 минут
    assert plan.p90_s == 91 * 60
    brief = steps["Анкета"]
    assert brief.started == 10 and brief.done == 1 and brief.median_s == 10 * 60
    assert steps["Итог"].started == 0 and steps["Итог"].median_s is None
    assert [s.title for s in funnel.step_times([])] == [t for t, _, _ in funnel.STEP_EVENTS]


def test_end_before_start_is_ignored():
    """Конец раньше начала (часы, ручная правка базы): время не отрицательное, шаг не закрыт."""
    steps = {
        s.title: s
        for s in funnel.step_times(
            [ev("p", "plan_confirmed", 0), ev("p", "project_created", 5)]
        )
    }
    assert steps["План"].started == 1 and steps["План"].done == 0


def test_brief_exit_counts_every_block():
    blocks = load_config()["blocks"]
    first = blocks[0]["id"]
    rows = [({}, {}), ({}, {})]  # анкета без единого ответа
    out = funnel.brief_exit(rows)
    assert [b.block_id for b in out] == [b["id"] for b in blocks]
    assert {b.block_id: b.count for b in out}[first] == 2
    assert sum(b.count for b in out) == 2


def test_funnel_api(client, make_client):
    register(client)
    new_project(client)  # черновик
    ready_project(client)  # анкета заполнена
    op = staff(make_client)
    assert client.get(f"{API}/admin/funnel").status_code == 403
    assert op.get(f"{API}/admin/funnel", params={"days": 0}).status_code == 422
    f = op.get(f"{API}/admin/funnel", params={"days": 30}).json()
    counts = {s["status"]: s["count"] for s in f["statuses"]}
    assert counts["draft"] == 1 and counts["brief_done"] == 1
    assert [s["status"] for s in f["statuses"]][0] == "draft"  # порядок пути клиента
    assert f["projects"] == 2
    steps = {s["title"]: s for s in f["steps"]}
    assert steps["План"]["started"] == 2 and steps["План"]["done"] == 1
    assert steps["Анкета"]["done"] == 1
    # черновик анкету не начинал, заполненная не брошена
    assert sum(b["count"] for b in f["brief_exit"]) == 0


def test_funnel_skips_archived(client, make_client):
    register(client)
    pid = new_project(client)
    assert client.delete(f"{API}/projects/{pid}").status_code in (200, 204)
    f = staff(make_client).get(f"{API}/admin/funnel").json()
    assert f["projects"] == 0 and all(s["count"] == 0 for s in f["statuses"])


def test_funnel_abandoned_brief_in_first_block(client, make_client):
    from tests.conftest import template_id

    register(client)
    pid = new_project(client)
    tid = template_id(client)
    client.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": tid})
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    client.post(f"{API}/projects/{pid}/apartment/confirm", json={"base_version": a["version"]})
    f = staff(make_client).get(f"{API}/admin/funnel").json()
    exits = [b for b in f["brief_exit"] if b["count"]]
    assert [(b["block_id"], b["count"]) for b in exits] == [(load_config()["blocks"][0]["id"], 1)]
    assert {s["title"]: s["done"] for s in f["steps"]}["План"] == 1
