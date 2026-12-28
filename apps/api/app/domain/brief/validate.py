"""Проверка одного ответа анкеты по типу вопроса."""

from typing import Any

from app.domain.brief.config import AUTO

ROLES = {"adult", "child", "elderly"}
GENDERS = {"m", "f", None}


class AnswerError(ValueError):
    pass


def _ids(q: dict[str, Any]) -> set[str]:
    return {o["id"] for o in q.get("options", [])}


def check_answer(q: dict[str, Any], v: Any, styles: set[str]) -> None:
    t = q["type"]
    if v == AUTO and t != "photos":
        if q.get("required"):
            raise AnswerError("Этот вопрос обязательный")
        return
    if t == "single":
        if not isinstance(v, str) or v not in _ids(q):
            raise AnswerError("Нет такого варианта")
    elif t in ("multi", "rank", "palette"):
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise AnswerError("Ожидается список вариантов")
        if len(set(v)) != len(v) or not set(v) <= _ids(q):
            raise AnswerError("Нет такого варианта")
        if q.get("limit") and len(v) > q["limit"]:
            raise AnswerError(f"Можно выбрать не больше {q['limit']}")
    elif t == "scale":
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
            raise AnswerError("Оценка от 1 до 5")
    elif t == "people":
        # ребёнка без возраста сохраняем: клиент только что его добавил. Отказ задержал бы и все
        # следующие ответы, они уходят одним запросом. Дальше не пустит is_answered (state.py)
        if not isinstance(v, list) or not 1 <= len(v) <= 12:
            raise AnswerError("Укажите от 1 до 12 человек")
        for p in v:
            if not isinstance(p, dict) or p.get("role") not in ROLES:
                raise AnswerError("Неизвестная роль")
            age = p.get("age")
            if age is not None and (not isinstance(age, int) or not 0 <= age <= 120):
                raise AnswerError("Возраст от 0 до 120")
            if p.get("gender") not in GENDERS:
                raise AnswerError("Неизвестный пол")
            if set(p) - {"role", "age", "gender"}:
                raise AnswerError("Лишние поля")
    elif t == "rooms":
        rows = {r["id"] for r in q["rows"]}
        vals = {x["id"] for x in q["values"]}
        if not isinstance(v, dict) or not set(v) <= rows or not set(v.values()) <= vals:
            raise AnswerError("Неверная матрица помещений")
    elif t == "pairs":
        # по индексу пары; null, если пару ещё не выбрали
        picked = {x for x in v if x is not None} if isinstance(v, list) else None
        if picked is None or len(v) > q.get("count", 3) or not picked <= styles:
            raise AnswerError("Неверный выбор пар")
    elif t == "photos":
        if not isinstance(v, list) or len(v) > q["limit"]:
            raise AnswerError(f"Можно добавить не больше {q['limit']} картинок")
        for x in v:
            if (
                not isinstance(x, dict)
                or set(x) != {"key", "tags"}
                or not isinstance(x["key"], str)
            ):
                raise AnswerError("Неверная картинка")
            tags = x["tags"]
            if not isinstance(tags, list) or not all(isinstance(i, str) for i in tags):
                raise AnswerError("Нет такой пометки")
            if len(set(tags)) != len(tags) or not set(tags) <= _ids(q):
                raise AnswerError("Нет такой пометки")
    elif t == "text":
        if not isinstance(v, str) or len(v) > q.get("max_length", 2000):
            raise AnswerError("Слишком длинный текст")
    else:
        raise AnswerError("Неизвестный тип вопроса")
