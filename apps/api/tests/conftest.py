"""Тесты идут на SQLite по умолчанию. С TEST_DATABASE_URL=postgresql+psycopg://... база
создаётся миграциями Alembic (так в CI), и заодно проверяется, что миграции совпадают с моделями.
"""

import atexit
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

TEST_DB = os.environ.get("TEST_DATABASE_URL")
if not TEST_DB:
    # своя база на процесс: части набора можно гонять одновременно
    db_file = Path(__file__).parent / f".test-{os.getpid()}.sqlite3"
    atexit.register(db_file.unlink, missing_ok=True)
    TEST_DB = f"sqlite:///{db_file}"
os.environ["DATABASE_URL"] = TEST_DB
os.environ.pop("REDIS_URL", None)
# в apps/api/.env может лежать настоящий ключ DeepSeek: тесты в сеть не ходят никогда
os.environ["LLM_PROVIDER"] = "none"
os.environ["DEEPSEEK_API_KEY"] = ""
os.environ.pop("LLM_RECORD", None)

from app.core.config import get_settings  # noqa: E402
from app.db.base import Base, get_engine, reset_engine  # noqa: E402
from app.main import create_app  # noqa: E402

IS_PG = TEST_DB.startswith("postgresql")
API = "/api/v1"


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    get_settings.cache_clear()
    reset_engine()
    engine = get_engine()
    if IS_PG:
        from alembic.config import Config

        from alembic import command

        cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
        cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
        with engine.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        command.upgrade(cfg, "head")
    else:
        Base.metadata.create_all(engine)
    yield
    reset_engine()


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield
    engine = get_engine()
    with engine.begin() as c:
        for table in reversed(Base.metadata.sorted_tables):
            c.execute(table.delete())


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(), headers={"x-gaudi-csrf": "1"}) as c:
        yield c


def consent_version(c: TestClient) -> str:
    return c.get(f"{API}/consents/current").json()["version"]


def register(
    c: TestClient, email: str = "anna@example.com", password: str = "secret123", name: str = "Анна"
) -> dict:
    r = c.post(
        f"{API}/auth/register",
        json={
            "name": name,
            "email": email,
            "password": password,
            "consent_version": consent_version(c),
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def s3() -> Iterator[None]:
    """S3 в памяти (moto)."""
    from moto import mock_aws

    from app.core import storage

    with mock_aws():
        storage.client.cache_clear()
        storage.public_client.cache_clear()
        storage.client().create_bucket(
            Bucket=get_settings().s3_bucket,
            CreateBucketConfiguration={"LocationConstraint": get_settings().s3_region},
        )
        yield
        storage.client.cache_clear()
        storage.public_client.cache_clear()


def new_project(c: TestClient, city: str = "spb") -> str:
    r = c.post(f"{API}/projects", json={"city": city})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def template_id(c: TestClient, slug_part: str = "Двухкомнатная") -> str:
    rows = c.get(f"{API}/templates").json()
    return next(t["id"] for t in rows if slug_part in t["complex_name"])


@pytest.fixture
def make_client() -> Iterator:
    """Отдельные клиенты со своими cookie: для проверок «чужой пользователь»."""
    app = create_app()
    opened: list[TestClient] = []

    def factory() -> TestClient:
        c = TestClient(app, headers={"x-gaudi-csrf": "1"})
        c.__enter__()
        opened.append(c)
        return c

    yield factory
    for c in opened:
        c.__exit__(None, None, None)
