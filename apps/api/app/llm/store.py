"""Кеш и журнал вызовов LLM в таблице llm_calls."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LlmCall


class DbStore:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, key: str) -> dict[str, Any] | None:
        row = self.db.scalar(select(LlmCall).where(LlmCall.key == key, LlmCall.ok.is_(True)))
        return row.response if row else None

    def put(self, **row: Any) -> None:
        existing = self.db.scalar(select(LlmCall).where(LlmCall.key == row["key"]))
        if existing is None:
            self.db.add(LlmCall(**row))
        else:
            for k, v in row.items():
                setattr(existing, k, v)
        self.db.flush()
