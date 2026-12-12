"""Проверка проекта в админке: отчёт, «решит дизайнер», заметка, «Одобрить и отправить» (G7, 2)."""

import uuid

from sqlalchemy import select

from app.db.base import session_scope
from app.db.models import Design, Event, Order
from app.services import generation
from tests.conftest import API
from tests.test_generation import _jobs, _ordered

VIOLATION = {"code": "H5", "room_id": "r1", "text": "к кровати нет прохода", "items": []}


def _generated(client, make_client, hard: list | None = None):
    oid, op = _ordered(client, make_client)
    generation.run(str(_jobs(oid)[0].id))
    if hard is not None:
        with session_scope() as db:
            d = db.scalars(select(Design)).one()
            d.report = {**d.report, "hard_violations": hard}  # отчёт под сценарий теста
    return oid, op


def test_design_view_for_review(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [VIOLATION, {**VIOLATION, "text": "ещё"}])
    d = op.get(f"{API}/admin/orders/{oid}/design").json()
    assert d["order_status"] == "review" and d["delivered_at"] is None
    v = d["design"]
    assert len(v["previews"]) == v["report"]["pages"] == len(v["preview_titles"])
    assert v["preview_titles"][0].startswith("Лист 1. ")
    # постоянная ссылка: роут отдаёт свежую подписанную на файл в S3
    r = op.get(v["previews"][0], follow_redirects=False)
    assert r.status_code == 302 and "/p01.png" in r.headers["location"]
    r = op.get(v["pdf_url"], follow_redirects=False)
    assert r.status_code == 302 and "/v1.pdf" in r.headers["location"]
    assert client.get(v["pdf_url"], follow_redirects=False).status_code == 403
    assert client.get(v["previews"][0], follow_redirects=False).status_code == 403
    assert op.get(f"{API}/admin/orders/{oid}/design/1/previews/999").status_code == 404
    assert v["hard"] == [
        {
            "key": "H5:r1",
            "code": "H5",
            "room_id": "r1",
            "text": f"{VIOLATION['text']}; ещё",  # оба текста видны до отметки
            "acknowledged": False,
        }
    ]
    assert isinstance(v["soft"], list) and isinstance(v["designer_todo"], list)
    assert v["note"] == ""


def test_hard_violation_blocks_until_acknowledged(client, make_client, s3) -> None:
    """Review Focus 2: неотмеченное жёсткое нарушение не даёт выдать проект."""
    oid, op = _generated(client, make_client, [VIOLATION])
    r = op.post(f"{API}/admin/orders/{oid}/design/1/approve")
    assert r.status_code == 409 and r.json()["error"]["code"] == "hard_violations"
    assert r.json()["error"]["details"]["keys"] == ["H5:r1"]

    r = op.patch(f"{API}/admin/orders/{oid}/design/1", json={"acknowledged": ["H9:r3"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_violation"
    r = op.patch(
        f"{API}/admin/orders/{oid}/design/1",
        json={"acknowledged": ["H5:r1"], "note": "  кровать подвинет дизайнер  "},
    )
    v = r.json()["design"]
    assert v["hard"][0]["acknowledged"] and v["note"] == "кровать подвинет дизайнер"

    r = op.post(f"{API}/admin/orders/{oid}/design/1/approve")
    assert r.status_code == 200
    d = r.json()
    assert (
        d["order_status"] == "delivered"
        and d["delivered_at"]
        and d["design"]["status"] == "approved"
    )
    with session_scope() as db:
        ev = db.scalars(select(Event).where(Event.name == "design_delivered")).one()
        assert ev.props == {"order_id": oid, "version": 1}
    # повторно и после выдачи ничего не меняется
    assert op.post(f"{API}/admin/orders/{oid}/design/1/approve").status_code == 409
    assert op.patch(f"{API}/admin/orders/{oid}/design/1", json={"note": "x"}).status_code == 409


def test_approve_only_latest_and_not_while_generating(client, make_client, s3) -> None:
    """Review Focus 1: старая версия или идущая генерация: 409, ничего не выдано."""
    oid, op = _generated(client, make_client, [])
    assert op.post(f"{API}/admin/orders/{oid}/regenerate").status_code == 200
    r = op.post(f"{API}/admin/orders/{oid}/design/1/approve")
    assert r.status_code == 409 and r.json()["error"]["code"] == "generation_running"
    generation.run(str(_jobs(oid)[-1].id))
    r = op.post(f"{API}/admin/orders/{oid}/design/1/approve")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_latest"
    with session_scope() as db:
        o = db.get(Order, uuid.UUID(oid))
        assert o is not None and o.status == "review" and o.delivered_at is None
    assert op.post(f"{API}/admin/orders/{oid}/design/3/approve").status_code == 404
    with session_scope() as db:  # нарушения настоящей генерации здесь не нужны
        for d in db.scalars(select(Design)):
            d.report = {**d.report, "hard_violations": []}
    assert op.post(f"{API}/admin/orders/{oid}/design/2/approve").status_code == 200


def test_review_endpoints_staff_only(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [])
    assert client.patch(f"{API}/admin/orders/{oid}/design/1", json={"note": "x"}).status_code == 403
    assert client.post(f"{API}/admin/orders/{oid}/design/1/approve").status_code == 403
    missing = "00000000-0000-4000-8000-000000000000"
    assert op.patch(f"{API}/admin/orders/{missing}/design/1", json={"note": "x"}).status_code == 404
    assert op.post(f"{API}/admin/orders/{missing}/design/1/approve").status_code == 404
    with session_scope() as db:
        o = db.get(Order, uuid.UUID(oid))
        assert o is not None and o.status == "review"


def test_previous_version_after_failed_regeneration(client, make_client, s3, monkeypatch) -> None:
    """Перегенерация упала: прошлую версию можно выдать, она последняя."""
    from app.core import storage

    oid, op = _generated(client, make_client, [])
    assert op.post(f"{API}/admin/orders/{oid}/regenerate").status_code == 200

    def boom(*a, **kw):
        raise RuntimeError("S3 недоступно")

    monkeypatch.setattr(storage, "put_bytes", boom)
    generation.run(str(_jobs(oid)[-1].id))
    assert op.get(f"{API}/admin/orders/{oid}/design").json()["order_status"] == "failed"
    r = op.post(f"{API}/admin/orders/{oid}/design/1/approve")
    assert r.status_code == 200 and r.json()["order_status"] == "delivered"
