"""Правка геометрии шаблона ЖК в админке через черновик (D-058)."""

import uuid

from tests.conftest import API, new_project, register, template_id
from tests.test_order_admin import staff


def _workspace(op, tid: str, reset: bool = False) -> str:
    r = op.post(f"{API}/admin/templates/{tid}/workspace", json={"reset": reset})
    assert r.status_code == 200, r.text
    return r.json()["project_id"]


def test_staff_only(client, make_client):
    register(client)
    tid = template_id(client)
    assert client.post(f"{API}/admin/templates/{tid}/workspace", json={}).status_code == 403
    op = staff(make_client)
    r = op.post(f"{API}/admin/templates/{uuid.uuid4()}/workspace", json={})
    assert r.status_code == 404


def test_workspace_edit_and_save(client, make_client):
    register(client)
    tid = template_id(client)
    # клиент взял шаблон до правки: его план от правки не меняется
    pid_client = new_project(client)
    client.post(f"{API}/projects/{pid_client}/plan/from-template", json={"template_id": tid})
    before_client = client.get(f"{API}/projects/{pid_client}/apartment").json()["model"]

    op = staff(make_client)
    t0 = next(t for t in op.get(f"{API}/admin/templates").json() if t["id"] == tid)
    ws = _workspace(op, tid)
    assert _workspace(op, tid) == ws  # второй раз тот же черновик
    a = op.get(f"{API}/admin/projects/{ws}/apartment").json()
    assert a["model"]["rooms"] and a["author"] == "operator"
    assert a["model"]["meta"]["underlay"] is None

    # правка: убираем одну комнату и сохраняем черновик
    m = a["model"]
    removed = m["rooms"].pop()
    r = op.put(
        f"{API}/admin/projects/{ws}/apartment", json={"model": m, "base_version": a["version"]}
    )
    assert r.status_code == 200, r.text
    # шаблон пока прежний: клиенты правку не видят, пока её не сохранили
    pub = next(t for t in client.get(f"{API}/templates").json() if t["id"] == tid)
    assert pub["area_m2"] == t0["area_m2"]

    r = op.patch(f"{API}/admin/templates/{tid}", json={"source_project_id": ws})
    assert r.status_code == 200, r.text
    assert r.json()["area_m2"] < t0["area_m2"]
    assert client.get(f"{API}/projects/{pid_client}/apartment").json()["model"] == before_client

    # черновик не виден в проектах сотрудника и в воронке
    assert all(p["id"] != ws for p in op.get(f"{API}/projects").json())
    assert op.get(f"{API}/admin/funnel").json()["projects"] == 1  # только проект клиента
    assert removed["id"]


def test_workspace_reset(client, make_client):
    register(client)
    tid = template_id(client)
    op = staff(make_client)
    ws = _workspace(op, tid)
    a = op.get(f"{API}/admin/projects/{ws}/apartment").json()
    m = a["model"]
    n = len(m["rooms"])
    m["rooms"].pop()
    op.put(f"{API}/admin/projects/{ws}/apartment", json={"model": m, "base_version": a["version"]})
    assert _workspace(op, tid, reset=True) == ws
    b = op.get(f"{API}/admin/projects/{ws}/apartment").json()
    assert len(b["model"]["rooms"]) == n and b["version"] > a["version"]


def test_patch_from_other_project_resets_workspace(client, make_client):
    """Шаблон обновили из другого проекта: черновик получает новую геометрию, а не затирает
    её старыми правками (ревью D-058, important 2)."""
    from tests.test_tz_api import ready_project

    register(client)
    tid = template_id(client)
    op = staff(make_client)
    ws = _workspace(op, tid)
    a = op.get(f"{API}/admin/projects/{ws}/apartment").json()
    m = a["model"]
    m["meta"]["ceiling_height"] = 3100
    op.put(f"{API}/admin/projects/{ws}/apartment", json={"model": m, "base_version": a["version"]})
    # новая геометрия из другого проекта
    other = ready_project(client)
    r = op.patch(f"{API}/admin/templates/{tid}", json={"source_project_id": other})
    assert r.status_code == 200, r.text
    b = op.get(f"{API}/admin/projects/{ws}/apartment").json()
    assert b["version"] > a["version"] and b["model"]["meta"]["ceiling_height"] != 3100
    assert _workspace(op, tid) == ws


def test_workspace_hidden_from_admin_lists(client, make_client):
    register(client)
    tid = template_id(client)
    op = staff(make_client)
    ws = _workspace(op, tid)
    assert all(p["id"] != ws for p in op.get(f"{API}/admin/projects").json())
    me = op.get(f"{API}/admin/users", params={"q": "operator@"}).json()[0]
    assert me["projects"] == 0
    assert op.get(f"{API}/admin/projects/{ws}").status_code == 200  # по ссылке открывается
