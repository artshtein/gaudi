"""Уборка неподтверждённых исходников референсов: удаляются только они и только через сутки."""

import os
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import cli
from app.core import storage
from app.core.config import get_settings
from app.db.base import session_scope
from app.db.models import Order, PlanSource, Project, User, ZhkTemplate
from app.services.cleanup import erase_deleted, remove_stale_raw
from app.workers.worker import GaudiWorker
from tests.conftest import API, new_project, register
from tests.test_brief_photos import add, picture, send

HOUR = 3600


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def age(root, key: str, hours: float) -> None:
    t = time.time() - hours * HOUR
    os.utime(root / key, (t, t))


def put(root, key: str, hours: float) -> str:
    storage.put_bytes(key, b"x", "image/jpeg")
    age(root, key, hours)
    return key


def test_removes_only_stale_unconfirmed_originals(client, local):
    register(client)
    pid = new_project(client)
    confirmed = add(client, pid)[0]["key"]
    age(local, confirmed, 1000)
    stale, fresh = send(client, pid, picture()), send(client, pid, picture())
    age(local, stale, 25)
    age(local, fresh, 23)
    name = uuid.uuid4().hex
    part = put(local, f"refs/{pid}/raw/{name}.part", 25)
    keep = [
        confirmed,
        fresh,
        put(local, f"refs/{pid}/{name}", 1000),
        put(local, f"refs/{pid}/raw/{name}.jpg", 1000),
        put(local, f"refs/{pid}/raw/notes.txt", 1000),
        put(local, f"refs/{pid}/raw/deep/{name}", 1000),
        put(local, f"refs/raw/{name}", 1000),
        put(local, f"plans/{pid}/{name}", 1000),
        put(local, f"plans/{pid}/raw/{name}", 1000),
        put(local, f"designs/{pid}/v1.pdf", 1000),
        put(local, f"refs/{uuid.uuid4()}/raw/{name}", 1000),  # проекта нет в базе
    ]
    assert remove_stale_raw() == 2
    assert storage.head_size(stale) is None and storage.head_size(part) is None
    assert [k for k in keep if storage.head_size(k) is None] == []
    assert remove_stale_raw() == 0
    # свежий исходник после уборки подтверждается как обычно
    r = client.post(
        f"{API}/projects/{pid}/brief/photos/q_references/commit", json={"file_key": fresh}
    )
    assert r.status_code == 200 and len(r.json()["photos"]) == 2


def test_archived_project_is_untouched(client, local):
    register(client)
    pid, live = new_project(client), new_project(client)
    kept, gone = send(client, pid, picture()), send(client, live, picture())
    for key in (kept, gone):
        age(local, key, 1000)
    assert client.delete(f"{API}/projects/{pid}").status_code in (200, 204)
    assert remove_stale_raw() == 1
    assert storage.head_size(kept) and storage.head_size(gone) is None


def test_empty_storage(local):
    assert remove_stale_raw() == 0


def test_s3(client, s3, monkeypatch):
    register(client)
    pid = new_project(client)
    raw, ready = f"refs/{pid}/raw/{uuid.uuid4().hex}", f"refs/{pid}/{uuid.uuid4().hex}.jpg"
    for key in (raw, ready):
        storage.put_bytes(key, b"x", "image/jpeg")
    assert remove_stale_raw() == 0
    now = time.time()
    monkeypatch.setattr("app.services.cleanup.time.time", lambda: now + 25 * HOUR)
    assert remove_stale_raw() == 1
    assert storage.head_size(raw) is None and storage.head_size(ready) == 1


def test_cli(client, local, capsys):
    register(client)
    pid = new_project(client)
    age(local, send(client, pid, picture()), 25)
    assert cli.main(["clean-raw"]) == 0
    assert "Удалено файлов: 1" in capsys.readouterr().out


def test_worker_enqueues_once_an_hour(monkeypatch):
    sent: list[str] = []
    clock = [1000.0]
    monkeypatch.setattr("app.workers.worker.Worker.run_maintenance_tasks", lambda self: None)
    monkeypatch.setattr("app.workers.worker.time.monotonic", lambda: clock[0])
    monkeypatch.setattr(
        "app.workers.worker.Queue",
        lambda name, connection: type("Q", (), {"enqueue": lambda self, f, **kw: sent.append(f)})(),
    )
    w = GaudiWorker.__new__(GaudiWorker)
    w.connection = None
    for t in (1000.0, 1600.0, 4599.0, 4601.0, 1000.0 + 24 * HOUR):
        clock[0] = t
        w.run_maintenance_tasks()
    raw, erase = "app.services.cleanup.remove_stale_raw", "app.services.cleanup.erase_deleted"
    assert sent == [raw, erase, raw, raw, erase]


def deleted(client, days: float, **project) -> str:
    """Проект клиента с файлами, удалённый days дней назад."""
    pid = new_project(client)
    for key in (f"plans/{pid}/a", f"plans/{pid}/a-underlay.png", f"refs/{pid}/b.jpg"):
        storage.put_bytes(key, b"x", "image/png")
    with session_scope() as db:
        db.add(
            PlanSource(
                project_id=uuid.UUID(pid),
                kind="upload",
                file_key=f"plans/{pid}/a",
                underlay_key=f"plans/{pid}/a-underlay.png",
                page_keys=[f"plans/{pid}/a"],
            )
        )
        db.commit()
    archive(pid, days)
    return pid


def archive(pid: str, days: float | None) -> None:
    with session_scope() as db:
        p = db.get(Project, uuid.UUID(pid))
        p.archived_at = None if days is None else datetime.now(UTC) - timedelta(days=days)
        db.commit()


def left(pid: str) -> int:
    return sum(pid in k for root in ("plans/", "refs/") for k, _ in storage.list_files(root))


def test_erases_only_projects_deleted_long_ago(client, local):
    register(client)
    old, recent, live = deleted(client, 31), deleted(client, 29), deleted(client, 31)
    archive(live, None)
    storage.put_bytes(f"designs/{old}/v1.pdf", b"x", "application/pdf")
    storage.put_bytes(f"plans/{uuid.uuid4()}/a", b"x", "image/png")  # проекта нет в базе
    assert erase_deleted() == 3
    assert (left(old), left(recent), left(live)) == (0, 3, 3)
    assert storage.head_size(f"designs/{old}/v1.pdf") == 1
    assert len(list(storage.list_files("plans/"))) == 5
    with session_scope() as db:
        src = {str(x.project_id): x for x in db.scalars(select(PlanSource))}
        assert (src[old].file_key, src[old].underlay_key, src[old].page_keys) == (None, None, [])
        assert src[recent].file_key
        assert db.get(Project, uuid.UUID(old)) is not None  # запись о проекте остаётся
    assert erase_deleted() == 0


@pytest.mark.parametrize("status", ["queued", "delivered", "cancelled"])
def test_ordered_project_is_never_erased(client, local, status):
    register(client)
    pid = deleted(client, 400)
    with session_scope() as db:
        db.add(Order(project_id=uuid.UUID(pid), package={}, status=status))
        db.commit()
    assert erase_deleted() == 0 and left(pid) == 3


def test_template_workspace_and_staff_projects_are_never_erased(client, local):
    register(client)
    workspace, own = deleted(client, 400), deleted(client, 400)
    with session_scope() as db:
        db.add(
            ZhkTemplate(
                slug="t", city="moscow", developer="d", complex_name="c", rooms_count=1,
                area_m2=30, model={}, workspace_project_id=uuid.UUID(workspace),
            )
        )  # fmt: skip
        db.commit()
    assert erase_deleted() == 3 and left(workspace) == 3 and left(own) == 0
    staff = deleted(client, 400)
    with session_scope() as db:
        db.scalars(select(User)).one().role = "operator"
        db.commit()
    assert erase_deleted() == 0 and left(staff) == 3
