import uuid

import pytest

from app.db.base import session_scope
from app.db.models import Order
from tests.conftest import API, register


def test_create_default_and_list(client):
    register(client)
    r = client.post(f"{API}/projects", json={"city": "spb"})
    assert r.status_code == 201
    p = r.json()
    assert p["title"] == "Моя квартира"
    assert p["status"] == "draft"
    assert p["step"] == {"index": 1, "total": 5, "key": "plan", "label": "План", "route": "plan"}
    assert [x["id"] for x in client.get(f"{API}/projects").json()] == [p["id"]]


def test_patch_and_archive(client):
    register(client)
    pid = client.post(
        f"{API}/projects", json={"city": "moscow", "address": " ул. Тестовая "}
    ).json()["id"]
    r = client.patch(f"{API}/projects/{pid}", json={"title": "Двушка", "address": ""})
    assert r.status_code == 200
    assert r.json()["title"] == "Двушка"
    assert r.json()["address"] is None
    assert client.delete(f"{API}/projects/{pid}").status_code == 204
    assert client.get(f"{API}/projects/{pid}").status_code == 404
    assert client.get(f"{API}/projects").json() == []


def test_invalid_city(client):
    register(client)
    assert client.post(f"{API}/projects", json={"city": "kazan"}).status_code == 422


def test_requires_auth(client):
    assert client.get(f"{API}/projects").status_code == 401
    assert client.post(f"{API}/projects", json={"city": "spb"}).status_code == 401


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "", None),
        ("patch", "", {"title": "чужое"}),
        ("delete", "", None),
    ],
)
def test_stranger_gets_404(make_client, method, path, body):
    owner, stranger = make_client(), make_client()
    register(owner, email="owner@example.com")
    register(stranger, email="stranger@example.com")
    pid = owner.post(f"{API}/projects", json={"city": "spb"}).json()["id"]
    kwargs = {"json": body} if body is not None else {}
    r = getattr(stranger, method)(f"{API}/projects/{pid}{path}", **kwargs)
    assert r.status_code == 404
    assert owner.get(f"{API}/projects/{pid}").json()["title"] == "Моя квартира"


def test_unknown_project_404(client):
    register(client)
    assert client.get(f"{API}/projects/{uuid.uuid4()}").status_code == 404


def test_blank_title_rejected(client):
    register(client)
    pid = client.post(f"{API}/projects", json={"city": "spb"}).json()["id"]
    assert client.patch(f"{API}/projects/{pid}", json={"title": "   "}).status_code == 422
    assert client.get(f"{API}/projects/{pid}").json()["title"] == "Моя квартира"


@pytest.mark.parametrize(
    "status,code",
    [("queued", 409), ("review", 409), ("failed", 409), ("delivered", 204), ("cancelled", 204)],
)
def test_project_in_work_cannot_be_deleted(client, status, code):
    """Команда уже делает проект: удаление спрятало бы от клиента его заказ."""
    register(client)
    pid = client.post(f"{API}/projects", json={"city": "spb"}).json()["id"]
    with session_scope() as db:
        db.add(Order(project_id=uuid.UUID(pid), status=status, package={}))
        db.commit()
    r = client.delete(f"{API}/projects/{pid}")
    assert r.status_code == code
    if code == 409:
        assert r.json()["error"]["code"] == "order_in_work"
        assert client.get(f"{API}/projects/{pid}").status_code == 200
