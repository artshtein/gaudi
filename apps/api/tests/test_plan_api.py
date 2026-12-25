import io

import pymupdf
import pytest
from PIL import Image

from app.core import storage
from tests.conftest import API, new_project, register, template_id


def _pdf(pages: int = 2) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"План, страница {i + 1}")
        page.draw_rect(pymupdf.Rect(100, 100, 400, 300))
    return doc.tobytes()


def test_templates_list_and_filter(client):
    register(client)
    rows = client.get(f"{API}/templates").json()
    assert len(rows) == 5
    assert all(t["is_demo"] and t["model"]["walls"] for t in rows)
    two = client.get(f"{API}/templates", params={"rooms": 2}).json()
    assert {t["rooms_count"] for t in two} == {2}
    assert (
        client.get(f"{API}/templates", params={"q": "евро"})
        .json()[0]["complex_name"]
        .startswith("Евродвушка")
    )


def test_template_flow_versions_and_confirm(client):
    register(client)
    pid = new_project(client)
    r = client.post(
        f"{API}/projects/{pid}/plan/from-template", json={"template_id": template_id(client)}
    )
    assert r.status_code == 200 and r.json()["has_apartment"]
    proj = client.get(f"{API}/projects/{pid}").json()
    assert proj["status"] == "plan_review" and proj["step"]["route"] == "plan/review"

    a = client.get(f"{API}/projects/{pid}/apartment").json()
    assert a["version"] == 1 and a["status"] == "draft" and a["issues"] == []
    model = a["model"]
    model["meta"]["ceiling_height"] = 2800
    r = client.put(f"{API}/projects/{pid}/apartment", json={"model": model, "base_version": 1})
    assert r.status_code == 200 and r.json()["version"] == 1  # автосохранение не плодит версии
    assert (
        client.put(
            f"{API}/projects/{pid}/apartment", json={"model": model, "base_version": 0}
        ).status_code
        == 409
    )

    r = client.post(f"{API}/projects/{pid}/apartment/confirm", json={"base_version": 1})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    proj = client.get(f"{API}/projects/{pid}").json()
    assert proj["status"] == "plan_confirmed" and proj["step"]["key"] == "brief"

    # правка после подтверждения: новая версия и снова шаг «План»
    r = client.put(f"{API}/projects/{pid}/apartment", json={"model": model, "base_version": 1})
    assert r.json()["version"] == 2 and r.json()["status"] == "draft"
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "plan_review"


def test_confirm_blocked_by_errors(client):
    register(client)
    pid = new_project(client)
    client.post(
        f"{API}/projects/{pid}/plan/from-template", json={"template_id": template_id(client)}
    )
    model = client.get(f"{API}/projects/{pid}/apartment").json()["model"]
    model["openings"][0]["width"] = 40000
    client.put(f"{API}/projects/{pid}/apartment", json={"model": model, "base_version": 1})
    r = client.post(f"{API}/projects/{pid}/apartment/confirm", json={"base_version": 1})
    assert r.status_code == 422 and r.json()["error"]["code"] == "plan_invalid"
    v = client.post(f"{API}/projects/{pid}/apartment/validate", json={"model": model}).json()
    assert any(i["code"] == "opening_outside" for i in v["issues"])


def test_detect_rooms(client):
    register(client)
    pid = new_project(client)
    client.post(
        f"{API}/projects/{pid}/plan/from-template", json={"template_id": template_id(client)}
    )
    model = client.get(f"{API}/projects/{pid}/apartment").json()["model"]
    r = client.post(f"{API}/projects/{pid}/apartment/detect-rooms", json={"model": model})
    assert len(r.json()["polygons"]) == len(model["rooms"])


def test_manual_and_measurer(client):
    register(client)
    pid = new_project(client)
    r = client.post(
        f"{API}/projects/{pid}/measurer-request",
        json={"phone": "+70000000000", "address": "Тестовая, 1", "preferred_time": "вечер"},
    )
    assert r.status_code == 201 and r.json()["measurer_request"]
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "plan_pending"
    r = client.post(f"{API}/projects/{pid}/plan/manual", json={})
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    assert a["model"]["walls"] == [] and a["issues"][0]["code"] == "no_walls"


def test_upload_pdf_flow(client, s3):
    register(client)
    pid = new_project(client)
    bad = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "a.exe", "content_type": "application/x-msdownload", "size": 10},
    )
    assert bad.json()["error"]["code"] == "file_type"
    big = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "a.pdf", "content_type": "application/pdf", "size": 30 * 1024 * 1024},
    )
    assert big.json()["error"]["code"] == "file_size"

    r = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "plan.pdf", "content_type": "application/pdf", "size": 1000},
    )
    assert r.status_code == 200
    up = r.json()
    assert up["fields"]["key"] == up["file_key"]
    storage.put_bytes(up["file_key"], _pdf(2), "application/pdf")

    r = client.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": up["file_key"]})
    assert r.status_code == 200, r.text
    plan = r.json()
    assert len(plan["pages"]) == 2 and plan["chosen_page"] is None
    assert plan["job_status"] is None
    assert client.get(f"{API}/projects/{pid}").json()["step"]["route"] == "plan/processing"

    r = client.post(f"{API}/projects/{pid}/plan/page", json={"page": 1})
    assert r.json()["chosen_page"] == 1
    assert r.json()["job_status"] == "needs_operator" and "инженер" in r.json()["job_message"]

    r = client.post(f"{API}/projects/{pid}/plan/manual", json={"use_underlay": True})
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    assert a["underlay_url"] and a["model"]["meta"]["underlay"]["key"].endswith("underlay1.png")


def test_upload_signature_checked(client, s3):
    register(client)
    pid = new_project(client)
    up = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "x.png", "content_type": "image/png", "size": 10},
    ).json()
    storage.put_bytes(up["file_key"], b"MZ not an image", "image/png")
    r = client.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": up["file_key"]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "file_type"
    r = client.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": "plans/other/x"})
    assert r.status_code == 404


def test_stranger_cannot_touch_plan(make_client):
    owner, stranger = make_client(), make_client()
    register(owner, email="o@example.com")
    register(stranger, email="s@example.com")
    pid = new_project(owner)
    owner.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": template_id(owner)})
    for method, path, body in [
        ("get", "apartment", None),
        ("put", "apartment", {"model": {}, "base_version": 1}),
        ("post", "apartment/confirm", {"base_version": 1}),
        ("get", "plan", None),
        ("post", "plan/manual", {}),
        ("post", "measurer-request", {"phone": "+70000000000", "address": "Улица"}),
    ]:
        kwargs = {"json": body} if body is not None else {}
        r = getattr(stranger, method)(f"{API}/projects/{pid}/{path}", **kwargs)
        assert r.status_code in (404, 422), (path, r.status_code)
        if r.status_code == 422:  # тело не прошло схему раньше проверки владельца
            assert method == "put"


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIC"])
def test_phone_photo_is_turned_and_loses_geotag(client, s3, fmt):
    """Фото плана с телефона: подложка повёрнута, в хранилище не остаётся EXIF с координатами."""
    from tests.test_brief_photos import picture

    register(client)
    pid = new_project(client)
    data = picture(fmt, size=(640, 400))
    assert b"SecretCamera" in data
    up = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "IMG_1.HEIC", "content_type": f"image/{fmt.lower()}", "size": len(data)},
    ).json()
    storage.put_bytes(up["file_key"], data, "image/heic")
    r = client.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": up["file_key"]})
    assert r.status_code == 200, r.text
    assert r.json()["underlay_url"]
    stored = {k: storage.get_bytes(k) for k, _ in storage.list_files(f"plans/{pid}/")}
    assert set(stored) == {up["file_key"], f"{up['file_key']}-underlay.png"}
    for body in stored.values():
        img = Image.open(io.BytesIO(body))
        assert img.size == (400, 640) and not img.getexif()
        assert b"Secret" not in body and b"Exif" not in body
    # повтор запроса не ломается о заменённый исходник
    r = client.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": up["file_key"]})
    assert r.status_code == 200


def test_heic_pixel_limit():
    """Полный кадр айфона 48 Мп проходит, кадр больше предела отклоняется до распаковки."""
    import pillow_heif

    from app.domain import files

    def heic(size) -> bytes:
        buf = io.BytesIO()
        pillow_heif.from_pillow(Image.new("RGB", size, "white")).save(buf, quality=10)
        return buf.getvalue()

    iphone = heic((8064, 6048))
    small = files.photo_to_jpeg(files.open_heic(iphone))
    assert Image.open(io.BytesIO(small)).size == (2000, 1500)
    with pytest.raises(ValueError):
        files.open_heic(heic((8064, 6400)))
