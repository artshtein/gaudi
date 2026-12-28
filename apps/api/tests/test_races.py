"""Одновременные запросы к одному проекту (ревью 25.12). SQLite строк не блокирует, поэтому
проверяем, что роут берёт проект под блокировкой; сама блокировка работает на Postgres."""

import io
from typing import Any

import pytest
from PIL import Image

from app.core import storage
from app.domain import files
from app.routers import brief, brief_photos, concepts, order, projects, tz
from tests.conftest import API, new_project, register
from tests.test_brief_photos import base, local, picture, send  # noqa: F401

ROUTES = [
    (brief, "post", "/brief/complete", None),
    (concepts, "post", "/concepts/select", {"slug": "x"}),
    (order, "post", "/order", None),
    (projects, "delete", "", None),
    (tz, "get", "/tz", None),
    (tz, "post", "/tz/resolve", {"conflict_id": "x", "option_id": "y"}),
    (tz, "post", "/tz/confirm", None),
]


@pytest.mark.parametrize(("module", "method", "path", "body"), ROUTES, ids=lambda x: str(x)[-24:])
def test_route_locks_project(
    client, monkeypatch, module: Any, method: str, path: str, body: Any
) -> None:
    register(client)
    pid = new_project(client)
    asked: list[bool] = []
    original = module.owned_project

    def spy(*a: Any, lock: bool = False) -> Any:
        asked.append(lock)
        return original(*a, lock=lock)

    monkeypatch.setattr(module, "owned_project", spy)
    client.request(method, f"{API}/projects/{pid}{path}", json=body)
    assert asked == [True]


def test_same_photo_committed_twice_at_once(client, make_client, monkeypatch, local) -> None:  # noqa: F811
    register(client)
    pid = new_project(client)
    other = make_client()
    other.cookies.update(client.cookies)
    key = send(client, pid, picture())
    original = files.photo_to_jpeg
    nested: list[int] = []

    def slow(data: bytes) -> bytes:
        if not nested:
            nested.append(0)
            nested[0] = other.post(f"{base(pid)}/commit", json={"file_key": key}).status_code
        return original(data)

    monkeypatch.setattr(brief_photos.files, "photo_to_jpeg", slow)
    r = client.post(f"{base(pid)}/commit", json={"file_key": key})
    assert (nested, r.status_code) == ([200], 200)
    assert len(r.json()["photos"]) == 1


@pytest.mark.parametrize("kind", ["PNG", "WEBP"])
def test_unpacked_size_is_limited(kind: str) -> None:
    buf = io.BytesIO()
    Image.new("1" if kind == "PNG" else "RGB", (8000, 5100)).save(buf, format=kind)
    with pytest.raises(ValueError, match="большая"):
        files.photo_to_jpeg(buf.getvalue())


def test_upload_refused_before_reading_body(client) -> None:
    def body() -> Any:
        raise AssertionError("тело читать не должны")
        yield b""

    r = client.post(storage.UPLOAD_URL, content=body(), headers={"content-length": "999999999"})
    assert r.status_code == 413
    assert client.post(storage.UPLOAD_URL, content=iter([b"x"])).status_code == 413
