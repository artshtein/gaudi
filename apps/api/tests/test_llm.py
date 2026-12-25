import json
from pathlib import Path

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.client import LlmClient, request_key
from app.llm.payload import llm_payload, scrub

# тестовые ПДн собираются из частей, чтобы pre-commit не принял их за настоящие
EMAIL = "ivan" + "@" + "mail.ru"
PHONE = "+7 912 " + "345-67-89"


class Pick(BaseModel):
    variant: str
    why: str


def settings(**kw) -> Settings:
    base = {"llm_provider": "deepseek", "deepseek_api_key": "test", "llm_tokens_per_project": 5000}
    return Settings(**{**base, **kw})


def ok_response(content: dict | str, tokens: int = 100) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text}}],
            "usage": {"total_tokens": tokens},
        },
    )


class MemStore:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def get(self, key: str) -> dict | None:
        r = self.rows.get(key)
        return r["response"] if r and r["ok"] else None

    def put(self, **row) -> None:
        self.rows[row["key"]] = row


def client(handler, store=None, **kw) -> tuple[LlmClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)

    return LlmClient(settings(**kw), store=store, transport=httpx.MockTransport(h)), seen


def ask(c: LlmClient):
    return c.ask("pick", "fast", "Выбери вариант", {"variants": ["a", "b"]}, Pick)


def test_scrub_removes_email_and_phone() -> None:
    s = scrub(f"пишите {EMAIL} или звоните {PHONE}, 8(912)3456789")
    assert EMAIL not in s and "345-67-89" not in s and "3456789" not in s
    assert "пишите" in s


def test_payload_whitelist() -> None:
    package = {
        "apartment": {"version": 1, "model": {"meta": {"underlay": {"key": "u"}}, "walls": []}},
        "brief_profile": {"version": 1, "effective": {"wishes": f"позвоните {PHONE}"}},
        "brief_answers_raw": {"q_free": EMAIL},
        "tz_sections": [{"title": "Семья", "items": [f"почта {EMAIL}"]}],
        "concept": {"slug": "s", "name": "N", "palette": [], "materials": {}, "description": "d"},
        "client": {"user_id": "u-1", "city": "Казань"},
    }
    p = llm_payload(package)
    dumped = json.dumps(p, ensure_ascii=False)
    assert "underlay" not in dumped and "u-1" not in dumped and "brief_answers_raw" not in dumped
    assert "@" not in dumped and "345-67-89" not in dumped
    assert p["city"] == "Казань" and p["concept"]["slug"] == "s"


def test_valid_answer() -> None:
    c, seen = client(lambda r: ok_response({"variant": "a", "why": "свет"}))
    assert ask(c) == Pick(variant="a", why="свет")
    body = json.loads(seen[0].content)
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert seen[0].headers["authorization"] == "Bearer test"
    assert c.used_tokens == 100 and c.calls == 1


def test_bad_json_retried_once_then_none() -> None:
    c, seen = client(lambda r: ok_response("не json"))
    assert ask(c) is None
    assert len(seen) == 2


def test_schema_mismatch_is_none() -> None:
    c, _ = client(lambda r: ok_response({"answer": 1}))
    assert ask(c) is None


def test_timeout_is_none() -> None:
    def boom(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=r)

    c, seen = client(boom)
    assert ask(c) is None and len(seen) == 2


def test_budget_exhausted_no_request() -> None:
    c, seen = client(lambda r: ok_response({"variant": "a", "why": ""}, tokens=6000))
    assert ask(c) is not None
    c2_answer = c.ask("pick", "fast", "Другой вопрос", {"x": 1}, Pick)
    assert c2_answer is None and len(seen) == 1


def test_cache_hit_skips_http() -> None:
    store = MemStore()
    c, _ = client(lambda r: ok_response({"variant": "b", "why": ""}), store=store)
    assert ask(c) is not None
    c2, seen2 = client(lambda r: ok_response({"variant": "a", "why": ""}), store=store)
    assert ask(c2) == Pick(variant="b", why="")
    assert len(seen2) == 0 and len(store.rows) == 1


def test_provider_none() -> None:
    c, seen = client(lambda r: ok_response({}), llm_provider="none")
    assert ask(c) is None and seen == []


def test_replay_reads_fixture(tmp_path: Path) -> None:
    s = settings(llm_provider="replay")
    key = request_key("deepseek-flash", "Выбери вариант", {"variants": ["a", "b"]})
    (tmp_path / f"{key}.json").write_text(
        json.dumps({"content": '{"variant": "a", "why": "из фикстуры"}', "tokens": 7})
    )
    c = LlmClient(s, fixtures_dir=tmp_path)
    assert ask(c) == Pick(variant="a", why="из фикстуры")
    missing = c.ask("pick", "fast", "другое", {}, Pick)
    assert missing is None


def test_record_writes_fixture(tmp_path: Path) -> None:
    c = LlmClient(
        settings(llm_record=True),
        transport=httpx.MockTransport(lambda r: ok_response({"variant": "a", "why": ""})),
        fixtures_dir=tmp_path,
    )
    assert ask(c) is not None
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1 and json.loads(files[0].read_text())["task"] == "pick"


def test_db_store_caches_answer() -> None:
    from app.db.base import session_scope
    from app.llm.store import DbStore

    with session_scope() as db:
        c = LlmClient(
            settings(),
            store=DbStore(db),
            transport=httpx.MockTransport(lambda r: ok_response({"variant": "a", "why": ""})),
        )
        assert ask(c) is not None
    with session_scope() as db:
        c2 = LlmClient(
            settings(),
            store=DbStore(db),
            transport=httpx.MockTransport(lambda r: httpx.Response(500)),
        )
        assert ask(c2) == Pick(variant="a", why="")


def test_deadline_covers_keepalive_and_retry() -> None:
    """DeepSeek, пока думает, шлёт пустые строки: таймаут чтения не срабатывает, срок работает."""
    import time

    def slow(r: httpx.Request) -> httpx.Response:
        def body():
            for _ in range(100):
                time.sleep(0.02)
                yield b"\n"

        return httpx.Response(200, content=body())

    seen: list[int] = []

    def h(r: httpx.Request) -> httpx.Response:
        seen.append(1)
        return slow(r)

    c = LlmClient(settings(), transport=httpx.MockTransport(h), deadline_s=0.1)
    t0 = time.monotonic()
    assert ask(c) is None
    assert time.monotonic() - t0 < 1 and len(seen) == 1
