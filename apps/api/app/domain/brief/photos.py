"""Ответ на вопрос типа photos: [{"key": "refs/<проект>/<имя>.jpg", "tags": ["color"]}].

Какие картинки есть в ответе, решают только загрузка и удаление на сервере
(routers/brief_photos.py). Автосохранение анкеты присылает список из браузера, он мог устареть,
поэтому из него берутся только пометки.
"""

import re
import uuid
from typing import Any

from app.domain.brief.validate import AnswerError

Photo = dict[str, Any]
NAME = re.compile(r"[0-9a-f]{32}\.jpg")


def prefix(project_id: uuid.UUID) -> str:
    return f"refs/{project_id}/"


def raw_key(project_id: uuid.UUID) -> str:
    """Куда браузер кладёт исходник. Он удаляется, как только готова копия без метаданных."""
    return f"{prefix(project_id)}raw/{uuid.uuid4().hex}"


def key_from_raw(project_id: uuid.UUID, raw: str) -> str | None:
    """Ключ готовой картинки по ключу исходника. None, если ключ не из этого проекта."""
    m = re.fullmatch(re.escape(prefix(project_id)) + r"raw/([0-9a-f]{32})", raw)
    return f"{prefix(project_id)}{m[1]}.jpg" if m else None


def stored(v: Any) -> list[Photo]:
    """Картинки из сохранённого ответа; чужой формат (вопрос сменил тип) считается пустым."""
    if not isinstance(v, list):
        return []
    return [
        {"key": x["key"], "tags": list(x.get("tags") or [])}
        for x in v
        if isinstance(x, dict) and isinstance(x.get("key"), str)
    ]


def merge_tags(saved: Any, incoming: list[Photo], own: str) -> list[Photo]:
    """Пометки из incoming для сохранённых картинок. Ключ другого проекта это ошибка, а уже
    удалённая картинка своего проекта просто пропускается."""
    if any(not x["key"].startswith(own) for x in incoming):
        raise AnswerError("Картинка не из этого проекта")
    tags = {x["key"]: x["tags"] for x in incoming}
    return [{**x, "tags": tags.get(x["key"], x["tags"])} for x in stored(saved)]
