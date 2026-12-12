from sqlalchemy import select

from app.db.base import get_engine
from app.db.models import Event
from tests.conftest import API, register


def test_client_event_saved(client):
    register(client)
    pid = client.post(f"{API}/projects", json={"city": "spb"}).json()["id"]
    r = client.post(
        f"{API}/events",
        json={"name": "plan_method_selected", "project_id": pid, "props": {"method": "template"}},
    )
    assert r.status_code == 202
    with get_engine().connect() as c:
        names = c.execute(select(Event.name).order_by(Event.ts)).scalars().all()
    assert names == ["signup", "project_created", "plan_method_selected"]


def test_server_only_and_unknown_rejected(client):
    register(client)
    for name in ["signup", "order_created", "hack"]:
        assert client.post(f"{API}/events", json={"name": name}).status_code == 400


def test_props_limit(client):
    register(client)
    r = client.post(f"{API}/events", json={"name": "concepts_shown", "props": {"x": "a" * 3000}})
    assert r.status_code == 400 and r.json()["error"]["code"] == "props_too_large"


def test_event_on_stranger_project(make_client):
    owner, stranger = make_client(), make_client()
    register(owner, email="o@example.com")
    register(stranger, email="s@example.com")
    pid = owner.post(f"{API}/projects", json={"city": "spb"}).json()["id"]
    r = stranger.post(f"{API}/events", json={"name": "concepts_shown", "project_id": pid})
    assert r.status_code == 404


def test_requires_auth(client):
    assert client.post(f"{API}/events", json={"name": "concepts_shown"}).status_code == 401
