"""Локальное хранилище для dev и e2e: файлы на диске, ссылки с подписью и сроком (G7, задача 3)."""

import time

import pytest
from pydantic import ValidationError

from app.core import storage
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from tests.conftest import API, new_project, register


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_put_get_and_signed_link(local, client) -> None:
    storage.put_bytes("designs/o1/v1.pdf", b"%PDF-1", "application/pdf")
    assert storage.get_bytes("designs/o1/v1.pdf") == b"%PDF-1"
    assert storage.head_size("designs/o1/v1.pdf") == 6 and storage.head_size("nope") is None
    url = storage.presign_get("designs/o1/v1.pdf")
    assert url.startswith("/api/v1/files/designs/o1/v1.pdf?exp=")
    r = client.get(url)
    assert r.status_code == 200 and r.content == b"%PDF-1"
    assert r.headers["content-type"] == "application/pdf"


def test_bad_or_expired_signature(local, client) -> None:
    storage.put_bytes("designs/o1/v1.pdf", b"%PDF-1", "application/pdf")
    exp = int(time.time()) + 60
    sig = storage.sign("designs/o1/v1.pdf", exp)
    other = storage.sign("designs/o2/v1.pdf", exp)  # подпись другого файла
    assert client.get(f"{API}/files/designs/o1/v1.pdf?exp={exp}&sig={other}").status_code == 403
    assert client.get(f"{API}/files/designs/o1/v1.pdf?exp={exp + 1}&sig={sig}").status_code == 403
    old = int(time.time()) - 1
    old_sig = storage.sign("designs/o1/v1.pdf", old)
    assert client.get(f"{API}/files/designs/o1/v1.pdf?exp={old}&sig={old_sig}").status_code == 403
    assert client.get(f"{API}/files/designs/o1/v1.pdf?exp={exp}&sig={sig}").status_code == 200


def test_key_cannot_escape_storage(local, client) -> None:
    (local.parent / "secret.txt").write_text("нельзя")
    (local / "x").mkdir()
    (local / "x" / "link.txt").symlink_to(local.parent / "secret.txt")  # ссылка наружу
    with pytest.raises(ValueError):
        storage.local_path("../secret.txt")
    exp = int(time.time()) + 60
    # %2e%2e httpx не схлопывает: запрос доходит до роута /files с «..» в ключе
    for key, raw in (("x/../../secret.txt", "x/%2e%2e/%2e%2e/secret.txt"), ("x/link.txt", None)):
        r = client.get(f"{API}/files/{raw or key}?exp={exp}&sig={storage.sign(key, exp)}")
        assert r.request.url.path.startswith(f"{API}/files/")
        assert r.status_code == 404


def test_link_quotes_key_and_opens_inline(local, client) -> None:
    storage.put_bytes("designs/o 1#/v1.pdf", b"%PDF-1", "application/pdf")
    r = client.get(storage.presign_get("designs/o 1#/v1.pdf"))
    assert r.status_code == 200 and r.content == b"%PDF-1"
    assert r.headers["content-disposition"].startswith("inline")
    assert "gaudi-proekt-v1.pdf" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_no_plan_upload_in_local(local, client) -> None:
    with pytest.raises(ApiError) as e:
        storage.presign_upload("plans/p/1", "image/png", 100)
    assert e.value.status == 503
    register(client)
    pid = new_project(client)
    r = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "a.png", "content_type": "image/png", "size": 10},
    )
    assert r.status_code == 503 and r.json()["error"]["code"] == "upload_unavailable"


def test_files_route_off_with_s3(client) -> None:
    exp = int(time.time()) + 60
    sig = storage.sign("a.pdf", exp)
    assert client.get(f"{API}/files/a.pdf?exp={exp}&sig={sig}").status_code == 404


def test_local_only_in_dev_test_e2e() -> None:
    for env in ("production", "prod", "staging"):
        with pytest.raises(ValidationError):
            Settings(env=env, storage_backend="local")
    for env in ("dev", "test", "e2e"):
        assert Settings(env=env, storage_backend="local").storage_backend == "local"
