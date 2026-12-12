"""Выдача проекта клиенту: до выдачи «готовим», после выдачи ссылка на PDF (G7, задача 3)."""

from app.core import storage
from app.services import generation
from tests.conftest import API, register
from tests.test_generation import _jobs, _ordered
from tests.test_order_review import _generated


def _pid(op, oid: str) -> str:
    return next(o["project_id"] for o in op.get(f"{API}/admin/orders").json() if o["id"] == oid)


def test_client_sees_preparing_until_delivered(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [])
    pid = _pid(op, oid)
    o = client.get(f"{API}/projects/{pid}/order").json()
    assert o["stage"] == "preparing" and o["pdf_url"] is None and o["delivered_at"] is None
    assert "status" not in o  # внутренние статусы клиенту не уходят
    assert op.post(f"{API}/admin/orders/{oid}/design/1/approve").status_code == 200
    o = client.get(f"{API}/projects/{pid}/order").json()
    assert o["stage"] == "delivered" and o["delivered_at"] is not None
    assert o["pdf_url"] == f"{API}/projects/{pid}/order/pdf"
    r = client.get(o["pdf_url"], follow_redirects=False)
    assert r.status_code == 302 and f"designs/{oid}/v1.pdf" in r.headers["location"]


def test_failed_generation_still_preparing_for_client(client, make_client, s3, monkeypatch) -> None:
    """Review Focus 5, клиентская часть: ошибка генерации клиенту не видна."""
    oid, op = _ordered(client, make_client)

    def boom(*a, **kw):
        raise RuntimeError("S3 недоступно")

    monkeypatch.setattr(storage, "put_bytes", boom)
    generation.run(str(_jobs(oid)[0].id))
    assert op.get(f"{API}/admin/orders/{oid}/design").json()["order_status"] == "failed"
    o = client.get(f"{API}/projects/{_pid(op, oid)}/order").json()
    assert o["stage"] == "preparing" and o["pdf_url"] is None


def test_foreign_client_gets_404_and_no_pdf_before_delivery(client, make_client, s3) -> None:
    """Review Focus 3: чужой клиент не видит заказ, владелец не видит PDF до выдачи."""
    oid, op = _generated(client, make_client, [])
    pid = _pid(op, oid)
    other = make_client()
    register(other, "other@example.com", name="Борис")
    assert other.get(f"{API}/projects/{pid}/order").status_code == 404
    assert other.get(f"{API}/projects/{pid}/order/pdf").status_code == 404
    assert client.get(f"{API}/projects/{pid}/order").json()["pdf_url"] is None
    assert client.get(f"{API}/projects/{pid}/order/pdf").status_code == 404  # до выдачи нет
    assert op.post(f"{API}/admin/orders/{oid}/design/1/approve").status_code == 200
    assert other.get(f"{API}/projects/{pid}/order").status_code == 404
    assert other.get(f"{API}/projects/{pid}/order/pdf").status_code == 404
    assert client.get(f"{API}/projects/{pid}/order/pdf", follow_redirects=False).status_code == 302


def test_cancelled_order_for_client(client, make_client) -> None:
    oid, op = _ordered(client, make_client)
    assert op.patch(f"{API}/admin/orders/{oid}", json={"status": "cancelled"}).status_code == 200
    o = client.get(f"{API}/projects/{_pid(op, oid)}/order").json()
    assert o["stage"] == "cancelled" and o["pdf_url"] is None
