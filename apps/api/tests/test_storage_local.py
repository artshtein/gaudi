"""Локальное хранилище для dev и e2e: файлы на диске, ссылки с подписью и сроком (G7, задача 3)."""

import time

import pytest
from pydantic import ValidationError

from app.core import storage
from app.core.config import Settings, get_settings
from tests.conftest import API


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
    with pytest.raises(ValueError):
        storage.local_path("../secret.txt")
    exp = int(time.time()) + 60
    key = "x/../../secret.txt"
    r = client.get(f"{API}/files/{key}?exp={exp}&sig={storage.sign(key, exp)}")
    assert r.status_code == 404


def test_files_route_off_with_s3(client) -> None:
    exp = int(time.time()) + 60
    sig = storage.sign("a.pdf", exp)
    assert client.get(f"{API}/files/a.pdf?exp={exp}&sig={sig}").status_code == 404


def test_local_forbidden_in_production() -> None:
    with pytest.raises(ValidationError):
        Settings(env="production", storage_backend="local")
    assert Settings(env="dev", storage_backend="local").storage_backend == "local"
