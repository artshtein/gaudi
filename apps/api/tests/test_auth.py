from sqlalchemy import select

from app.db.base import get_engine
from app.db.models import Consent, Event
from tests.conftest import API, consent_version, register


def test_register_logs_in_and_stores_consent(client):
    user = register(client)
    assert user["email"] == "anna@example.com"
    assert client.get(f"{API}/auth/me").json()["id"] == user["id"]
    with get_engine().connect() as c:
        consent = c.execute(select(Consent)).one()
        assert consent.version == consent_version(client)
        assert consent.ip
        assert c.execute(select(Event.name)).scalars().all() == ["signup"]


def test_register_requires_current_consent(client):
    r = client.post(
        f"{API}/auth/register",
        json={
            "name": "А",
            "email": "a@example.com",
            "password": "secret123",
            "consent_version": "old",
        },
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "consent_outdated"


def test_register_without_consent_field_is_rejected(client):
    r = client.post(
        f"{API}/auth/register",
        json={"name": "А", "email": "a@example.com", "password": "secret123"},
    )
    assert r.status_code == 422


def test_duplicate_email_case_insensitive(client):
    register(client)
    r = client.post(
        f"{API}/auth/register",
        json={
            "name": "Б",
            "email": "ANNA@example.com",
            "password": "secret123",
            "consent_version": consent_version(client),
        },
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


def test_weak_password(client):
    for pw in ["short1", "onlyletters", "12345678"]:
        r = client.post(
            f"{API}/auth/register",
            json={
                "name": "А",
                "email": "a@example.com",
                "password": pw,
                "consent_version": consent_version(client),
            },
        )
        assert r.status_code == 422, pw


def test_login_logout(client, make_client):
    register(client)
    c2 = make_client()
    assert c2.get(f"{API}/auth/me").status_code == 401
    r = c2.post(f"{API}/auth/login", json={"email": "Anna@Example.com", "password": "secret123"})
    assert r.status_code == 200
    assert c2.get(f"{API}/auth/me").status_code == 200
    assert c2.post(f"{API}/auth/logout").status_code == 204
    assert c2.get(f"{API}/auth/me").status_code == 401
    assert c2.post(f"{API}/auth/refresh").status_code == 401


def test_wrong_password_then_lock_after_five(client, make_client):
    register(client)
    c = make_client()
    for _ in range(5):
        r = c.post(f"{API}/auth/login", json={"email": "anna@example.com", "password": "nope1234"})
        assert r.status_code == 401
    r = c.post(f"{API}/auth/login", json={"email": "anna@example.com", "password": "secret123"})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "account_locked"


def test_ip_limit(client, make_client):
    c = make_client()
    codes = [
        c.post(
            f"{API}/auth/login", json={"email": f"x{i}@example.com", "password": "x"}
        ).status_code
        for i in range(11)
    ]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


def test_refresh_rotates_and_reuse_revokes_all(client):
    register(client)
    old_rt = client.cookies.get("gaudi_rt")
    assert client.post(f"{API}/auth/refresh").status_code == 200
    new_rt = client.cookies.get("gaudi_rt")
    assert new_rt and new_rt != old_rt
    # кто-то предъявил старый токен: закрываем все сессии
    client.cookies.set("gaudi_rt", old_rt, path="/api/v1/auth")
    assert client.post(f"{API}/auth/refresh").status_code == 401
    client.cookies.set("gaudi_rt", new_rt, path="/api/v1/auth")
    assert client.post(f"{API}/auth/refresh").status_code == 401


def test_cookies_are_httponly(client):
    r = client.post(
        f"{API}/auth/register",
        json={
            "name": "А",
            "email": "a@example.com",
            "password": "secret123",
            "consent_version": consent_version(client),
        },
    )
    set_cookie = r.headers.get_list("set-cookie")
    assert len(set_cookie) == 2
    assert all("httponly" in h.lower() and "samesite=lax" in h.lower() for h in set_cookie)


def test_csrf_header_required(client):
    r = client.post(
        f"{API}/auth/login",
        headers={"x-gaudi-csrf": ""},
        json={"email": "a@example.com", "password": "x"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf"


def test_register_race_gives_409_not_500(client, monkeypatch) -> None:
    """Два одновременных запроса с одним email: проверка «уже есть» проходит у обоих,
    второй упирается в уникальный индекс и должен получить 409, а не 500."""
    register(client, "race@example.com")
    import app.routers.auth as auth

    real = auth.select

    def blind(*a, **kw):  # проверка на существующий email «не видит» первого пользователя
        q = real(*a, **kw)
        return q.where(False) if a and getattr(a[0], "key", "") == "id" else q

    monkeypatch.setattr(auth, "select", blind)
    r = client.post(
        f"{API}/auth/register",
        json={
            "name": "Гонка",
            "email": "race@example.com",
            "password": "secret123",
            "consent_version": consent_version(client),
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
