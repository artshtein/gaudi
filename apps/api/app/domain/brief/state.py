"""Производные переменные, переменные плана, видимость вопросов, прогресс.

Производные и видимость повторены во фронте (features/brief/logic.ts), тесты сверяют обе
реализации на packages/brief/fixtures.
"""

from typing import Any

from app.domain.apartment.model import ApartmentModel
from app.domain.brief.config import AUTO, load_config, questions
from app.domain.brief.logic import apply, truthy

LIVING_TYPES = {"bedroom", "living", "kids", "office"}
SANITARY = {"bathroom", "toilet", "bathroom_combined"}


def plan_vars(model: ApartmentModel | None) -> dict[str, Any]:
    if model is None:
        return {}
    from app.domain.apartment.geometry import total_area_m2

    rooms = model.rooms
    baths = [r for r in rooms if r.type in SANITARY]
    return {
        "rooms_count": sum(1 for r in rooms if r.type in LIVING_TYPES),
        "area": total_area_m2(model),
        "has_kitchen_living": any(r.type == "kitchen_living" for r in rooms),
        "has_living": any(r.type == "living" for r in rooms),
        "has_balcony": any(r.type in ("balcony", "loggia") for r in rooms),
        "bathrooms": len(baths),
        "bathroom_max_area": max((r.area_m2 or 0 for r in baths), default=0),
        "has_gas": any(f.type == "gas_pipe" for f in model.fixed),
    }


def _ans(answers: dict[str, Any], qid: str) -> Any:
    v = answers.get(qid)
    return None if v == AUTO else v


def default_rooms(answers: dict[str, Any], kids_count: int, plan: dict[str, Any]) -> dict[str, str]:
    wfh = _ans(answers, "q_wfh")
    needs = _ans(answers, "q_wfh_needs") or []
    overnight = _ans(answers, "q_guests_overnight")
    hobbies = _ans(answers, "q_hobbies") or []
    return {
        # в студии жилых комнат нет: спальня по умолчанию зоной
        "bedroom_parents": "zone" if plan.get("rooms_count") == 0 else "room",
        "kids": "room" if kids_count else "none",
        "office": "none"
        if wfh in (None, "none")
        else ("room" if "quiet_door" in needs else "zone"),
        "wardrobe": "none",
        "laundry": "none",
        "storage": "none",
        "guest": "room"
        if overnight == "often"
        else ("zone" if overnight == "sometimes" else "none"),
        "sport": "zone" if "sport" in hobbies else "none",
    }


def derived(answers: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    # ответ другого типа (старый, вопрос сменил тип в brief.yaml) считаем пустым
    raw_people = _ans(answers, "q_people")
    people = [p for p in raw_people if isinstance(p, dict)] if isinstance(raw_people, list) else []
    kids = [p for p in people if p.get("role") == "child"]
    ages = [p["age"] for p in kids if isinstance(p.get("age"), int)]
    raw_pets = _ans(answers, "q_pets")
    pets = raw_pets if isinstance(raw_pets, list) else []
    kids_count = len(kids)
    raw_rooms = _ans(answers, "q_rooms")
    rooms = {
        **default_rooms(answers, kids_count, plan),
        **(raw_rooms if isinstance(raw_rooms, dict) else {}),
    }
    if not kids_count:
        rooms["kids"] = "none"
    kids_rooms = _ans(answers, "q_kids_rooms")
    needed = 0
    for row, mode in rooms.items():
        if mode != "room":
            continue
        needed += (kids_count if kids_rooms == "separate" else 1) if row == "kids" else 1
    kitchen = _ans(answers, "q_kitchen_type")
    combined = kitchen == "kitchen_living" or (
        kitchen != "separate" and bool(plan.get("has_kitchen_living"))
    )
    if not combined:
        needed += 1  # гостиная отдельной комнатой
    return {
        "people_count": len(people),
        "adults_count": sum(1 for p in people if p.get("role") == "adult"),
        "kids_count": kids_count,
        "elderly_count": sum(1 for p in people if p.get("role") == "elderly"),
        "max_kid_age": max(ages) if ages else None,
        "min_kid_age": min(ages) if ages else None,
        "has_pets": any(p != "none" for p in pets),
        "has_cat": "cat" in pets,
        "has_dog": "small_dog" in pets or "big_dog" in pets,
        "rooms": rooms,
        "rooms_needed": needed,
    }


def context(answers: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    return {"answers": answers, "plan": plan, "derived": derived(answers, plan)}


def _shown(rule: Any, ctx: dict[str, Any]) -> bool:
    return rule is None or truthy(apply(rule, ctx))


def resolve(answers: dict[str, Any], plan: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Видимые вопросы и действующие ответы.

    Идём по порядку анкеты, условия видят только ответы на уже видимые вопросы. Так ответ на
    вопрос, который потом скрылся (гости стали «редко»), не влияет на следующие условия.
    """
    cfg = load_config()
    effective: dict[str, Any] = {}
    vis: list[str] = []
    for b in cfg["blocks"]:
        if not _shown(b.get("show_if"), context(effective, plan)):
            continue
        for q in b["questions"]:
            if _shown(q.get("show_if"), context(effective, plan)):
                vis.append(q["id"])
                if q["id"] in answers:
                    effective[q["id"]] = answers[q["id"]]
    return vis, effective


def visible_questions(answers: dict[str, Any], plan: dict[str, Any]) -> list[str]:
    return resolve(answers, plan)[0]


def visible_options(q: dict[str, Any], ctx: dict[str, Any]) -> list[str]:
    return [o["id"] for o in q.get("options", []) if _shown(o.get("show_if"), ctx)]


def is_answered(q: dict[str, Any], v: Any) -> bool:
    if v is None:
        return False
    if q.get("required"):
        if v == AUTO:
            return False
        if q["type"] == "people":
            # старый ответ другого типа не роняет progress: считаем его неотвеченным
            people = [p for p in v if isinstance(p, dict)] if isinstance(v, list) else []
            return any(p.get("role") == "adult" for p in people) and all(
                isinstance(p.get("age"), int) for p in people if p.get("role") == "child"
            )
        if isinstance(v, list):
            return len(v) > 0
    return True


def progress(answers: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    qmap = {q["id"]: q for _, q in questions()}
    vis = visible_questions(answers, plan)
    answered = [qid for qid in vis if is_answered(qmap[qid], answers.get(qid))]
    missing = [qid for qid in vis if qmap[qid].get("required") and qid not in answered]
    return {
        "total": len(vis),
        "answered": len(answered),
        "required_missing": missing,
        "visible": vis,
    }
