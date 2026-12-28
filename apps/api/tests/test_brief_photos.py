"""Картинки-референсы клиента (SPEC 5.5, P1): загрузка, пометки, удаление, лимит, владелец."""

import io
import json

import pillow_heif
import pytest
from PIL import Image

from app.core.config import get_settings
from app.domain.brief.config import question_map
from app.domain.brief.normalize import normalize
from tests.conftest import API, new_project, register
from tests.test_order_admin import staff, to_concept_selected
from tests.test_tz_api import BIG_FAMILY, ready_project

Q = "q_references"


@pytest.fixture(autouse=True)
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def picture(fmt: str = "JPEG", size=(60, 40)) -> bytes:
    """Картинка с геометкой, комментарием камеры и поворотом в EXIF."""
    img = Image.new("RGB", size, "red")
    exif = Image.Exif()
    exif[0x0112] = 6  # снято боком
    exif[0x010F] = "SecretCamera"
    exif.get_ifd(0x8825).update({1: "N", 2: (59.0, 56.0, 3.0), 3: "E", 4: (30.0, 18.0, 5.0)})
    buf = io.BytesIO()
    if fmt == "HEIC":  # как айфон: поворот и в EXIF, и в самом контейнере
        pillow_heif.from_pillow(img).save(buf, exif=exif.tobytes())
        return buf.getvalue()
    extra = {"comment": b"SecretComment"} if fmt == "JPEG" else {}
    img.save(buf, format=fmt, exif=exif, **extra)
    return buf.getvalue()


def base(pid: str) -> str:
    return f"{API}/projects/{pid}/brief/photos/{Q}"


def send(c, pid: str, data: bytes, mime: str = "image/jpeg") -> str:
    r = c.post(
        f"{base(pid)}/upload-url",
        json={"filename": "a.jpg", "content_type": mime, "size": len(data)},
    )
    assert r.status_code == 200, r.text
    up = r.json()
    assert c.post(up["url"], data=up["fields"], files={"file": ("a", data)}).status_code == 204
    return up["file_key"]


def add(c, pid: str, data: bytes | None = None) -> list[dict]:
    key = send(c, pid, data or picture())
    r = c.post(f"{base(pid)}/commit", json={"file_key": key})
    assert r.status_code == 200, r.text
    return r.json()["photos"]


def answers(c, pid: str) -> dict:
    return c.get(f"{API}/projects/{pid}/brief").json()["answers"]


def test_question_is_optional_and_generic():
    q = question_map()[Q]
    assert q["type"] == "photos" and q["limit"] == 10 and not q.get("required")
    assert [o["label"] for o in q["options"]] == ["Цвет", "Мебель", "Свет", "Атмосфера"]


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIC"])
def test_upload_strips_exif_and_removes_original(client, local, fmt):
    register(client)
    pid = new_project(client)
    (photo,) = add(client, pid, picture(fmt))
    assert photo["key"].startswith(f"refs/{pid}/") and photo["tags"] == []
    files = [f for f in local.rglob("*") if f.is_file()]
    assert len(files) == 1  # исходник с геометкой удалён
    data = files[0].read_bytes()
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG" and img.size == (40, 60)  # поворот применён к пикселям
    assert not img.getexif() and b"Secret" not in data and b"Exif" not in data

    r = client.get(f"{base(pid)}/{photo['key'].rsplit('/', 1)[1]}")
    assert r.status_code == 200 and r.content == data
    assert r.headers["content-type"] == "image/jpeg"


def test_tags_are_saved_and_checked(client):
    register(client)
    pid = new_project(client)
    key = add(client, pid)[0]["key"]
    url = f"{API}/projects/{pid}/brief"
    ok = client.patch(url, json={"answers": {Q: [{"key": key, "tags": ["light", "color"]}]}})
    assert ok.status_code == 200
    assert answers(client, pid)[Q] == [{"key": key, "tags": ["light", "color"]}]
    for bad in (
        "auto",
        [{"key": key, "tags": ["price"]}],
        [{"key": key, "tags": ["color", "color"]}],
        [{"key": key, "tags": [], "note": "x"}],
        [key],
    ):
        r = client.patch(url, json={"answers": {Q: bad}})
        assert r.status_code == 422, bad


def test_autosave_never_loses_or_invents_photos(client):
    """Автосохранение с устаревшим списком не удаляет новую картинку и не возвращает удалённую."""
    register(client)
    pid = new_project(client)
    first = add(client, pid)[0]["key"]
    second = add(client, pid)[1]["key"]
    url = f"{API}/projects/{pid}/brief"
    client.patch(url, json={"answers": {Q: [{"key": first, "tags": ["color"]}]}})
    assert [x["key"] for x in answers(client, pid)[Q]] == [first, second]
    client.patch(url, json={"answers": {Q: None}})
    assert len(answers(client, pid)[Q]) == 2
    client.delete(f"{base(pid)}/{first.rsplit('/', 1)[1]}")
    r = client.patch(url, json={"answers": {Q: [{"key": first, "tags": []}], "q_floor": "auto"}})
    assert r.status_code == 200
    assert [x["key"] for x in answers(client, pid)[Q]] == [second]


def test_delete_removes_file(client, local):
    register(client)
    pid = new_project(client)
    name = add(client, pid)[0]["key"].rsplit("/", 1)[1]
    r = client.delete(f"{base(pid)}/{name}")
    assert r.status_code == 200 and r.json()["photos"] == []
    assert Q not in answers(client, pid)
    assert not [f for f in local.rglob("*") if f.is_file()]
    assert client.get(f"{base(pid)}/{name}").status_code == 404
    assert client.delete(f"{base(pid)}/{name}").status_code == 404


def test_limit_on_server(client):
    register(client)
    pid = new_project(client)
    spare = send(client, pid, picture())  # форма получена до того, как лимит кончился
    for _ in range(10):
        add(client, pid)
    r = client.post(f"{base(pid)}/commit", json={"file_key": spare})
    assert r.status_code == 409 and r.json()["error"]["code"] == "photos_limit"
    r = client.post(
        f"{base(pid)}/upload-url",
        json={"filename": "a.jpg", "content_type": "image/jpeg", "size": 10},
    )
    assert r.status_code == 409
    assert len(answers(client, pid)[Q]) == 10


def test_commit_twice_adds_once(client):
    register(client)
    pid = new_project(client)
    key = send(client, pid, picture())
    for _ in range(2):
        r = client.post(f"{base(pid)}/commit", json={"file_key": key})
        assert r.status_code == 200 and len(r.json()["photos"]) == 1


def test_bad_files(client, local):
    register(client)
    pid = new_project(client)
    for mime, size in (("application/pdf", 10), ("", 10), ("image/png", 26 * 1024**2)):
        r = client.post(
            f"{base(pid)}/upload-url", json={"filename": "a", "content_type": mime, "size": size}
        )
        assert r.status_code == 400, mime
    # тип по содержимому, а не по заявленному
    for data in (
        b"%PDF-1.4 x",
        b"<svg onload='x'/>",
        b"\xff\xd8\xff broken",
        b"\0\0\0\x1cftypheic broken",
    ):
        r = client.post(f"{base(pid)}/commit", json={"file_key": send(client, pid, data)})
        assert r.status_code == 400, data
    assert not [f for f in local.rglob("*") if f.is_file()]
    r = client.post(f"{base(pid)}/commit", json={"file_key": f"refs/{pid}/raw/{'0' * 32}"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "file_missing"


def test_only_photo_questions(client):
    register(client)
    pid = new_project(client)
    body = {"filename": "a.jpg", "content_type": "image/jpeg", "size": 10}
    url = f"{API}/projects/{pid}/brief/photos"
    assert client.post(f"{url}/q_floor/upload-url", json=body).status_code == 404
    assert client.post(f"{url}/q_nope/upload-url", json=body).status_code == 404


def test_stranger_and_foreign_key(client, make_client):
    register(client)
    pid = new_project(client)
    raw = send(client, pid, picture())
    key = add(client, pid)[0]["key"]
    name = key.rsplit("/", 1)[1]
    other = make_client()
    register(other, email="boris@example.com", name="Борис")
    body = {"filename": "a.jpg", "content_type": "image/jpeg", "size": 10}
    assert other.post(f"{base(pid)}/upload-url", json=body).status_code == 404
    assert other.post(f"{base(pid)}/commit", json={"file_key": raw}).status_code == 404
    assert other.get(f"{base(pid)}/{name}").status_code == 404
    assert other.delete(f"{base(pid)}/{name}").status_code == 404
    # свой проект, но ключ чужого
    mine = new_project(other)
    for k in (raw, key, f"refs/{mine}/raw/../../{pid}/{name}", f"plans/{mine}/{'0' * 32}"):
        assert other.post(f"{base(mine)}/commit", json={"file_key": k}).status_code == 404, k
    r = other.patch(
        f"{API}/projects/{mine}/brief", json={"answers": {Q: [{"key": key, "tags": []}]}}
    )
    assert r.status_code == 422
    assert other.get(f"{base(mine)}/{name}").status_code == 404
    assert Q not in answers(other, mine)


def test_photo_change_resets_tz_like_any_answer(client):
    register(client)
    pid = ready_project(client)
    client.get(f"{API}/projects/{pid}/tz")
    add(client, pid)
    assert client.get(f"{API}/projects/{pid}").json()["status"] == "brief_in_progress"
    assert client.get(f"{API}/projects/{pid}/brief").json()["completed_at"] is None


def test_profile_tz_and_admin(client, make_client):
    register(client)
    pid = ready_project(client)
    key = add(client, pid)[0]["key"]
    patch = {Q: [{"key": key, "tags": ["color", "mood"]}]}
    client.patch(f"{API}/projects/{pid}/brief", json={"answers": patch})
    client.post(f"{API}/projects/{pid}/brief/complete")
    t = client.get(f"{API}/projects/{pid}/tz").json()
    assert "Свои картинки: 1. Нравится: цвет, атмосфера" in t["tz_text"]
    assert key not in t["tz_text"]

    op = staff(make_client)
    d = op.get(f"{API}/admin/projects/{pid}").json()
    item = next(i for b in d["brief"]["blocks"] for i in b["items"] if i["photos"])
    assert item["answer"] == "Картинок: 1" and item["photos"][0]["tags"] == ["Цвет", "Атмосфера"]
    assert op.get(item["photos"][0]["url"]).headers["content-type"] == "image/jpeg"
    assert client.get(item["photos"][0]["url"]).status_code == 403


def test_normalize_photos():
    key = "refs/p/a.jpg"
    p = normalize({**BIG_FAMILY, Q: [{"key": key, "tags": ["color"]}]}, {})
    assert p["style"]["references"] == [{"key": key, "tags": ["color"]}]
    assert Q not in p["defaults_used"]
    # старые ответы, где вопроса ещё не было
    assert normalize(BIG_FAMILY, {})["style"]["references"] == []


def test_photos_never_reach_llm():
    from app.llm.payload import llm_payload

    refs = [{"key": "refs/p/a.jpg", "tags": ["color"]}]
    package = {
        "apartment": {"version": 1, "model": {"walls": []}},
        "brief_profile": {
            "version": 1,
            "effective": {"style": {"tone": "light", "references": refs}},
        },
        "brief_answers_raw": {Q: refs},
    }
    p = llm_payload(package)
    assert "refs/" not in json.dumps(p) and p["profile"]["style"] == {"tone": "light"}
    assert package["brief_profile"]["effective"]["style"]["references"] == refs


def test_order_package_has_photos_and_locks_them(client, make_client):
    register(client)
    pid = ready_project(client)
    key = add(client, pid)[0]["key"]
    ref = {"key": key, "tags": ["furniture"]}
    client.patch(f"{API}/projects/{pid}/brief", json={"answers": {Q: [ref]}})
    client.post(f"{API}/projects/{pid}/brief/complete")
    _, slug = to_concept_selected(client, pid)
    client.post(f"{API}/projects/{pid}/concepts/select", json={"slug": slug})
    assert client.post(f"{API}/projects/{pid}/order").status_code == 200
    op = staff(make_client)
    oid = op.get(f"{API}/admin/orders").json()[0]["id"]
    pkg = op.get(f"{API}/admin/orders/{oid}/package").json()
    assert pkg["brief_answers_raw"][Q] == [ref]
    assert pkg["brief_profile"]["effective"]["style"]["references"] == [ref]
    # заказанный проект не меняется, картинки пакета остаются на месте
    assert client.delete(f"{base(pid)}/{key.rsplit('/', 1)[1]}").status_code == 409
    assert client.post(f"{base(pid)}/commit", json={"file_key": key}).status_code == 409


def test_s3_delete(s3, monkeypatch):
    from app.core import storage

    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    get_settings.cache_clear()
    storage.put_bytes("refs/x", b"1", "image/jpeg")
    storage.delete("refs/x")
    storage.delete("refs/x")
    assert storage.head_size("refs/x") is None


def test_plan_picture_bomb_is_refused_before_decoding():
    from app.domain import files

    buf = io.BytesIO()
    Image.new("1", (12_000, 11_000)).save(buf, format="PNG")
    for fn in (files.without_metadata, lambda d: files.image_to_png(d, 2400)):
        with pytest.raises(ValueError, match="слишком большая"):
            fn(buf.getvalue())
    assert files._PHOTO_SLOTS._value == 2  # после ошибки место в очереди свободно
