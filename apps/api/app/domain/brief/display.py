"""Ответ анкеты в читаемом виде для админки: подписи вариантов вместо id."""

import json
from typing import Any

from app.domain.brief.tz import ROLE


def _labels(q: dict[str, Any]) -> dict[str, str]:
    return {str(o["id"]): str(o["label"]) for o in q.get("options", [])}


KID = {"m": "мальчик", "f": "девочка"}


def _person(x: Any) -> str:
    if not isinstance(x, dict):
        return str(x)
    role = str(x.get("role"))
    g = x.get("gender")
    who = (
        KID.get(g if isinstance(g, str) else "", "ребёнок")
        if role == "child"
        else ROLE.get(role, role)
    )
    return f"{who} {x['age']}" if isinstance(x.get("age"), int) else who


def answer_text(q: dict[str, Any], v: Any) -> str:
    """single: подпись варианта; multi и rank: подписи через запятую; scale и text как есть;
    people: «взрослый 40, мальчик 4»; rooms, pairs, palette компактным JSON. Неизвестный id
    варианта показывается как есть, форма ответа не проверяется: админка не должна падать
    на старых ответах."""
    if v is None:
        return ""
    labels = _labels(q)
    t = q.get("type")
    if t == "single" and isinstance(v, (str, int)):
        return labels.get(str(v), str(v))
    if t in ("multi", "rank") and isinstance(v, list) and all(isinstance(x, (str, int)) for x in v):
        return ", ".join(labels.get(str(x), str(x)) for x in v)
    if t == "photos" and isinstance(v, list):
        return f"Картинок: {len(v)}"
    if t == "people" and isinstance(v, list):
        return ", ".join(_person(x) for x in v)
    if isinstance(v, (str, int, float)) and not isinstance(v, bool):
        return str(v)
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
