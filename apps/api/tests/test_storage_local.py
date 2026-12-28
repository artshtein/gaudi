"""Локальное хранилище для dev и e2e: файлы на диске, ссылки с подписью и сроком (G7, задача 3)."""

import time

import pytest
from pydantic import ValidationError

from app.core import storage
from app.core.config import Settings, get_settings
from tests.conftest import API, new_project, register
from tests.test_plan_api import _pdf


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


def _upload_url(client, pid: str, ctype: str = "application/pdf", size: int = 1000) -> dict:
    r = client.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "plan.pdf", "content_type": ctype, "size": size},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _post(client, up: dict, data: bytes, **override):
    fields = {**up["fields"], **override}
    return client.post(
        up["url"], data=fields, files={"file": ("plan.pdf", data, "application/pdf")}
    )


def test_plan_upload_in_local(local, client) -> None:
    """Демо-стенд без S3 (D-077): браузер шлёт форму на /files/upload, дальше как с S3."""
    register(client)
    pid = new_project(client)
    up = _upload_url(client, pid)
    assert up["url"] == f"{API}/files/upload" and up["fields"]["key"] == up["file_key"]
    pdf = _pdf(2)  # один раз: случайный ID внутри PDF меняет длину файла на байт
    r = _post(client, up, pdf)
    assert r.status_code == 204, r.text
    assert storage.head_size(up["file_key"]) == len(pdf)
    r = client.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": up["file_key"]})
    assert r.status_code == 200, r.text
    assert len(r.json()["pages"]) == 2


def test_local_upload_checks_signature(local, client) -> None:
    register(client)
    pid = new_project(client)
    up = _upload_url(client, pid)
    other = _upload_url(client, pid)
    assert _post(client, up, b"%PDF-1", sig=other["fields"]["sig"]).status_code == 403
    assert _post(client, up, b"%PDF-1", key=other["file_key"]).status_code == 403
    assert _post(client, up, b"%PDF-1", max_bytes="999999999").status_code == 403
    assert _post(client, up, b"%PDF-1", content_type="image/png").status_code == 403
    old = int(time.time()) - 1
    expired = {
        "key": up["file_key"],
        "content_type": "application/pdf",
        "max_bytes": up["fields"]["max_bytes"],
        "exp": str(old),
    }
    expired["sig"] = storage.upload_sign(
        expired["key"], expired["content_type"], int(expired["max_bytes"]), old
    )
    assert _post(client, up, b"%PDF-1", **expired).status_code == 403
    assert storage.head_size(up["file_key"]) is None


def test_local_upload_size_limit(local, client, monkeypatch) -> None:
    monkeypatch.setenv("UPLOAD_MAX_BYTES", "100")
    get_settings.cache_clear()
    register(client)
    pid = new_project(client)
    up = _upload_url(client, pid, size=50)
    r = _post(client, up, b"%PDF-" + b"x" * 200)
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_size"
    assert storage.head_size(up["file_key"]) is None
    assert not list(local.rglob("*.part"))


def test_local_upload_key_cannot_escape(local, client) -> None:
    exp = int(time.time()) + 60
    key = "../escape.pdf"
    fields = {
        "key": key,
        "content_type": "application/pdf",
        "max_bytes": "1000",
        "exp": str(exp),
        "sig": storage.upload_sign(key, "application/pdf", 1000, exp),
    }
    r = client.post(
        f"{API}/files/upload", data=fields, files={"file": ("a.pdf", b"%PDF-1", "application/pdf")}
    )
    assert r.status_code == 404
    assert not (local.parent / "escape.pdf").exists()


def test_upload_route_off_with_s3(client) -> None:
    r = client.post(
        f"{API}/files/upload",
        data={"key": "a", "content_type": "x", "max_bytes": "1", "exp": "1", "sig": "x"},
        files={"file": ("a.pdf", b"%PDF-1", "application/pdf")},
    )
    assert r.status_code == 404


def test_files_route_off_with_s3(client) -> None:
    exp = int(time.time()) + 60
    sig = storage.sign("a.pdf", exp)
    assert client.get(f"{API}/files/a.pdf?exp={exp}&sig={sig}").status_code == 404


def test_local_only_in_dev_test_e2e_demo() -> None:
    for env in ("production", "prod", "staging"):
        with pytest.raises(ValidationError, match="STORAGE_BACKEND"):
            Settings(env=env, storage_backend="local", jwt_secret="x" * 40)
    for env in ("dev", "test", "e2e", "demo"):
        assert (
            Settings(env=env, storage_backend="local", jwt_secret="x" * 40).storage_backend
            == "local"
        )


def test_upload_form_works_without_csrf_header(local, client) -> None:
    """Браузер шлёт форму как в S3, без заголовков приложения: её защищает подпись."""
    form = storage.presign_upload("plans/p/a", "image/png", 100)
    del client.headers["x-gaudi-csrf"]
    r = client.post(form["url"], data=form["fields"], files={"file": ("a.png", b"1")})
    assert r.status_code == 204
    bad = {**form["fields"], "key": "plans/other/a"}
    r = client.post(form["url"], data=bad, files={"file": ("a.png", b"1")})
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_link"
