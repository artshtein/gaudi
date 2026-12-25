"""Клиент LLM (docs/GENERATOR.md 5.2). Провайдеры: deepseek, replay (фикстуры), none.

Любой сбой (сеть, таймаут, не JSON, не та схема, кончился бюджет) даёт None: вызывающий код
идёт по детерминированному пути. Исключения наружу не выходят.
"""

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings

log = logging.getLogger(__name__)

Tier = Literal["fast", "smart"]
FIXTURES = Path(__file__).parents[2] / "tests" / "llm_fixtures"
JSON_HINT = "\n\nОтветь только JSON-объектом по описанной схеме, без пояснений вне JSON."


class LlmStore(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def put(self, **row: Any) -> None: ...


def request_key(model: str, system: str, user: dict[str, Any]) -> str:
    raw = json.dumps([model, system, user], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


class LlmClient:
    def __init__(
        self,
        settings: Settings | None = None,
        store: LlmStore | None = None,
        transport: httpx.BaseTransport | None = None,
        fixtures_dir: Path | None = None,
        deadline_s: float | None = None,
    ) -> None:
        self.s = settings or get_settings()
        self.store = store
        self.transport = transport
        self.fixtures = fixtures_dir or FIXTURES
        self.used_tokens = 0
        # общий срок одного вопроса с повтором: DeepSeek, пока думает, шлёт пустые строки, и
        # таймаут чтения сам по себе не срабатывает
        self.deadline_s = deadline_s
        self.calls = 0

    @property
    def provider(self) -> str:
        return self.s.llm_provider

    def model_for(self, tier: Tier) -> str:
        return self.s.llm_model_smart if tier == "smart" else self.s.llm_model_fast

    def ask[T: BaseModel](
        self, task: str, tier: Tier, system: str, user: dict[str, Any], out: type[T]
    ) -> T | None:
        if self.provider == "none":
            return None
        model = self.model_for(tier)
        key = request_key(model, system, user)
        if self.store is not None and (cached := self.store.get(key)) is not None:
            return _parse(cached.get("content", ""), out)
        if self.provider == "replay":
            return self._replay(key, out)
        if self.used_tokens >= self.s.llm_tokens_per_project:
            log.info("llm: бюджет проекта исчерпан, %s пропущен", task)
            return None
        return self._call(task, model, key, system, user, out)

    def _replay[T: BaseModel](self, key: str, out: type[T]) -> T | None:
        path = self.fixtures / f"{key}.json"
        if not path.exists():
            return None
        return _parse(json.loads(path.read_text())["content"], out)

    def _call[T: BaseModel](
        self, task: str, model: str, key: str, system: str, user: dict[str, Any], out: type[T]
    ) -> T | None:
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system + JSON_HINT},
                {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": self.s.llm_max_output_tokens,
        }
        content, tokens, result, t0 = "", 0, None, time.monotonic()
        until = t0 + self.deadline_s if self.deadline_s is not None else None
        for _attempt in range(2):
            if until is not None and time.monotonic() >= until:
                break
            try:
                content, used = self._post(body, until)
            except (httpx.HTTPError, KeyError, ValueError) as e:
                log.warning("llm %s: %s", task, e)
                continue
            tokens += used
            result = _parse(content, out)
            if result is not None:
                break
        self.calls += 1
        self.used_tokens += tokens
        ms = int((time.monotonic() - t0) * 1000)
        if self.store is not None:
            self.store.put(
                key=key, task=task, model=model, request=body,
                response={"content": content} if result is not None else None,
                tokens=tokens, ms=ms, ok=result is not None,
            )  # fmt: skip
        if result is not None and self.s.llm_record:
            self.fixtures.mkdir(parents=True, exist_ok=True)
            (self.fixtures / f"{key}.json").write_text(
                json.dumps(
                    {"task": task, "model": model, "content": content, "tokens": tokens},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
        return result

    def _post(self, body: dict[str, Any], until: float | None = None) -> tuple[str, int]:
        timeout: float = self.s.llm_timeout_s
        if until is not None:
            timeout = min(timeout, max(until - time.monotonic(), 0.1))
        with httpx.Client(
            base_url=self.s.deepseek_base_url,
            timeout=timeout,
            transport=self.transport,
            headers={"Authorization": f"Bearer {self.s.deepseek_api_key or ''}"},
        ) as http:
            with http.stream("POST", "/chat/completions", json=body) as r:
                r.raise_for_status()
                raw = b""
                for chunk in r.iter_bytes():
                    raw += chunk
                    if until is not None and time.monotonic() >= until:
                        raise httpx.ReadTimeout("вышел срок ответа", request=r.request)
            data = json.loads(raw)
        return data["choices"][0]["message"]["content"], int(data["usage"]["total_tokens"])


def _parse[T: BaseModel](content: str, out: type[T]) -> T | None:
    try:
        return out.model_validate(json.loads(content))
    except (ValueError, ValidationError):
        return None
