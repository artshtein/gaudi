"""3D-сцена: клиенту своя квартира, мебель только после выдачи; сотруднику любая версия."""

import json
import uuid

from sqlalchemy import select

from app.domain.apartment.model import ApartmentModel
from app.generator.design import DesignModel, Furniture, Size3
from app.scene.build import build_scene
from tests.conftest import API, new_project, register, template_id
from tests.test_generation import _ordered
from tests.test_order_delivery import _pid
from tests.test_order_review import _generated


def _furniture(scene: dict) -> list:
    return [b for b in scene["boxes"] if b["kind"] == "furniture"]


def _with_plan(c) -> str:
    register(c)
    pid = new_project(c)
    tid = template_id(c, "Двухкомнатная")
    c.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": tid})
    return pid


def test_scene_owner_without_design(client) -> None:
    pid = _with_plan(client)
    r = client.get(f"{API}/projects/{pid}/scene")
    assert r.status_code == 200
    s = r.json()
    assert s["design_version"] is None and not _furniture(s)
    assert any(b["kind"] == "wall" for b in s["boxes"]) and s["floors"]
    assert {c["name"] for c in s["cameras"]} == {"top", "entrance"}


def test_scene_no_apartment_404(client) -> None:
    register(client)
    pid = new_project(client)
    assert client.get(f"{API}/projects/{pid}/scene").status_code == 404


def test_scene_foreign_project_404(client, make_client) -> None:
    pid = _with_plan(client)
    other = make_client()
    register(other, "other@example.com", name="Борис")
    assert other.get(f"{API}/projects/{pid}/scene").status_code == 404


def test_scene_before_delivery_hides_design(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [])
    s = client.get(f"{API}/projects/{_pid(op, oid)}/scene").json()
    assert s["design_version"] is None and not _furniture(s)


def test_scene_after_delivery_has_furniture(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [])
    assert op.post(f"{API}/admin/orders/{oid}/design/1/approve").status_code == 200
    s = client.get(f"{API}/projects/{_pid(op, oid)}/scene").json()
    assert s["design_version"] == 1 and _furniture(s)


def test_admin_scene_version(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [])
    s = op.get(f"{API}/admin/orders/{oid}/design/1/scene").json()
    assert s["design_version"] == 1 and _furniture(s)


def test_admin_scene_non_staff_403(client, make_client, s3) -> None:
    oid, _ = _generated(client, make_client, [])
    assert client.get(f"{API}/admin/orders/{oid}/design/1/scene").status_code == 403


def test_admin_scene_missing_version_404(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [])
    assert op.get(f"{API}/admin/orders/{oid}/design/9/scene").status_code == 404


def test_scene_size_large() -> None:
    """200 м²: 80 стен с проёмами и 150 предметов дают сцену меньше 200 КБ."""
    walls = [
        {
            "id": f"w{i}",
            "start": {"x": (i % 10) * 2000, "y": (i // 10) * 1500},
            "end": {"x": (i % 10) * 2000 + 1900, "y": (i // 10) * 1500},
            "thickness": 200,
        }
        for i in range(80)
    ]
    openings = [
        {
            "id": f"o{i}",
            "type": "window" if i % 2 else "door",
            "wall_id": f"w{i}",
            "offset": 400,
            "width": 900,
            "height": 1500,
            "sill_height": 800 if i % 2 else 0,
        }
        for i in range(80)
    ]
    apt = ApartmentModel.model_validate({"walls": walls, "openings": openings})
    furniture = [
        Furniture(
            id=f"f{i}",
            type="wardrobe",
            room_id="r",
            position={"x": i * 100, "y": 500},
            rotation=90 * (i % 4),
            size=Size3(w=1200, d=600, h=2200),
        )
        for i in range(150)
    ]
    design = DesignModel(
        order_id="o", apartment_version=1, profile_version=1, concept_slug="c", furniture=furniture
    )
    size = len(json.dumps(build_scene(apt, design, 1).model_dump(mode="json")))
    assert size < 200_000


def _set(model, oid_or_pid, **kw) -> None:
    from app.db.base import session_scope

    with session_scope() as db:
        obj = db.get(model, uuid.UUID(oid_or_pid))
        for k, v in kw.items():
            setattr(obj, k, v)


def test_scene_cancelled_order_without_furniture(client, make_client, s3) -> None:
    oid, op = _generated(client, make_client, [])
    assert op.patch(f"{API}/admin/orders/{oid}", json={"status": "cancelled"}).status_code == 200
    s = client.get(f"{API}/projects/{_pid(op, oid)}/scene").json()
    assert s["design_version"] is None and not _furniture(s)


def test_scene_recognizing_before_delivery_404(client) -> None:
    from app.db.models import Project

    pid = _with_plan(client)
    _set(Project, pid, status="plan_recognizing")
    assert client.get(f"{API}/projects/{pid}/scene").status_code == 404


def test_scene_after_delivery_uses_package_apartment(client, make_client, s3) -> None:
    """Квартира поменялась после выдачи: стены сцены из пакета заказа, под мебель."""
    from app.db.base import session_scope
    from app.db.models import Apartment

    oid, op = _generated(client, make_client, [])
    pid = _pid(op, oid)
    assert op.post(f"{API}/admin/orders/{oid}/design/1/approve").status_code == 200
    before = client.get(f"{API}/projects/{pid}/scene").json()
    with session_scope() as db:
        a = db.scalars(select(Apartment).order_by(Apartment.version.desc())).first()
        db.add(
            Apartment(
                project_id=a.project_id,
                version=a.version + 1,
                model={**a.model, "walls": a.model["walls"][:1], "openings": []},
            )
        )
    after = client.get(f"{API}/projects/{pid}/scene").json()
    assert after["boxes"] == before["boxes"]


def test_scene_delivered_without_approved_version(client, make_client) -> None:
    """Заказы до генератора закрыты вручную (D-052): сцена без мебели, без ошибки."""
    from app.db.models import Order

    oid, op = _ordered(client, make_client)
    _set(Order, oid, status="delivered")
    s = client.get(f"{API}/projects/{_pid(op, oid)}/scene").json()
    assert s["design_version"] is None and not _furniture(s)
