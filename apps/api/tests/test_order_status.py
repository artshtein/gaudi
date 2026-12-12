"""Статусы заказа: переходы, воркер, превью листов (G7, задача 1)."""

import uuid

import pytest
from sqlalchemy import select

from app.core import storage
from app.core.errors import ApiError
from app.db.base import session_scope
from app.db.models import Design, Order
from app.domain import order_status as st
from app.services import generation
from tests.conftest import API
from tests.test_generation import _jobs, _ordered


class _O:
    def __init__(self, status: str) -> None:
        self.status = status


def test_transitions() -> None:
    o = _O("queued")
    for to in ("generating", "review", "approved", "delivered"):
        st.move(o, to)  # type: ignore[arg-type]
        assert o.status == to
    for bad in ("generating", "cancelled", "review"):
        with pytest.raises(ApiError) as e:
            st.move(o, bad)  # type: ignore[arg-type]
        assert e.value.status == 409 and e.value.code == "bad_transition"
    o = _O("failed")
    st.move(o, "generating")  # type: ignore[arg-type]
    with pytest.raises(ApiError):
        st.move(_O("queued"), "zzz")  # type: ignore[arg-type]
    assert set(st.LABELS) == set(st.OrderStatus)


def _order(oid: str) -> Order:
    with session_scope() as db:
        o = db.get(Order, uuid.UUID(oid))
        assert o is not None
        db.expunge(o)
        return o


def test_worker_moves_status_and_saves_previews(client, make_client, s3) -> None:
    oid, op = _ordered(client, make_client)
    assert _order(oid).status == "queued"
    generation.run(str(_jobs(oid)[0].id))
    assert _order(oid).status == "review"
    with session_scope() as db:
        d = db.scalars(select(Design)).one()
        previews, pages = list(d.previews), d.report["pages"]
    assert len(previews) == pages and previews[0] == f"designs/{oid}/v1/p01.png"
    assert storage.get_bytes(previews[0]).startswith(b"\x89PNG")

    r = op.post(f"{API}/admin/orders/{oid}/regenerate")
    assert r.status_code == 200 and _order(oid).status == "generating"
    generation.run(str(_jobs(oid)[-1].id))
    assert _order(oid).status == "review"


def test_failed_generation_then_regenerate(client, make_client, monkeypatch) -> None:
    """Review Focus 5: ошибка генерации, заказ failed, «Перегенерировать» возвращает в работу."""
    oid, op = _ordered(client, make_client)

    def boom(*a, **kw):
        raise RuntimeError("S3 недоступно")

    monkeypatch.setattr(storage, "put_bytes", boom)
    generation.run(str(_jobs(oid)[0].id))
    assert _order(oid).status == "failed"
    assert client.get(f"{API}/admin/orders/{oid}/design").status_code == 403
    assert op.post(f"{API}/admin/orders/{oid}/regenerate").status_code == 200
    assert _order(oid).status == "generating"


def test_no_regenerate_after_delivery_and_manual_cancel_only(client, make_client, s3) -> None:
    """Review Focus 4: после выдачи новой генерации нет, вручную заказ можно только отменить."""
    oid, op = _ordered(client, make_client)
    generation.run(str(_jobs(oid)[0].id))
    with session_scope() as db:
        o = db.get(Order, uuid.UUID(oid))
        assert o is not None
        o.status = "delivered"
    r = op.post(f"{API}/admin/orders/{oid}/regenerate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "bad_transition"
    assert len(_jobs(oid)) == 1
    r = op.patch(f"{API}/admin/orders/{oid}", json={"status": "review"})
    assert r.status_code == 422
    assert op.patch(f"{API}/admin/orders/{oid}", json={"status": "cancelled"}).status_code == 409


def test_cancel_queued_order_and_worker_skips(client, make_client, s3) -> None:
    oid, op = _ordered(client, make_client)
    r = op.patch(f"{API}/admin/orders/{oid}", json={"status": "cancelled"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    generation.run(str(_jobs(oid)[0].id))
    assert _order(oid).status == "cancelled"
    assert _jobs(oid)[0].status == "failed" and "отменён" in (_jobs(oid)[0].error or "")
    with session_scope() as db:
        assert db.scalars(select(Design)).all() == []


def test_migration_maps_old_statuses(tmp_path, monkeypatch) -> None:
    """Старые статусы ручной обработки: in_work на проверку, done выдан."""
    import sqlalchemy as sa
    from alembic.config import Config

    from alembic import command

    url = f"sqlite:///{tmp_path / 'm.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "database_url", url)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0003")
    eng = sa.create_engine(url)
    with eng.begin() as c:
        for status in ("in_work", "done", "queued", "cancelled"):
            c.execute(
                sa.text(
                    "INSERT INTO orders (id, project_id, package, status, created_at) "
                    "VALUES (:id, :pid, '{}', :st, CURRENT_TIMESTAMP)"
                ),
                {"id": uuid.uuid4().hex, "pid": uuid.uuid4().hex, "st": status},
            )
    command.upgrade(cfg, "head")
    with eng.begin() as c:
        got = sorted(r[0] for r in c.execute(sa.text("SELECT status FROM orders")))
    assert got == ["cancelled", "delivered", "queued", "review"]
