"""Проверка реалистичности: профиль против квартиры (SPEC 5.6).

Правило: чистая функция (profile, apartment, plan) -> Conflict | None. У конфликта 2-3 решения,
каждое с патчем профиля (profile_patch.apply_patch). «Оставить, решит дизайнер» есть всегда.
"""

from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from shapely.geometry import Point as SPoint
from shapely.geometry import Polygon

from app.domain.apartment.model import ApartmentModel
from app.domain.brief.profile_patch import required_mode

Conflict = dict[str, Any]
DESIGNER = {"id": "designer", "label": "Оставить, решит дизайнер", "patch": {}}
ROOM_WORDS = {
    "bedroom_parents": "спальня",
    "kids": "детская",
    "office": "кабинет",
    "guest": "гостевая",
    "sport": "спортзал",
}
LIVING_KINDS = ("bedroom_parents", "kids", "office", "guest", "sport")
TIER_DOWN = {"premium": "mid", "mid": "budget"}
TIER_LABEL = {"budget": "доступный", "mid": "средний", "premium": "выше среднего"}


@lru_cache
def T() -> dict[str, Any]:
    return yaml.safe_load((Path(__file__).parent / "thresholds.yaml").read_text())


def _conflict(rid: str, level: str, title: str, text: str, why: str, options: list) -> Conflict:
    return {"id": rid, "level": level, "title": title, "text": text, "why": why, "options": options}


def _kids_rooms(p: dict[str, Any]) -> int:
    kids = p["household"]["kids_count"]
    if not kids or required_mode(p, "kids") != "room":
        return 0
    return kids if p["spaces"]["kids_rooms"] == "separate" else 1


def _needs_living(p: dict[str, Any], plan: dict[str, Any]) -> bool:
    kt = p["spaces"]["kitchen_type"]
    return not (kt == "kitchen_living" or (kt != "separate" and plan.get("has_kitchen_living")))


def rule_bedrooms(p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]) -> Conflict | None:
    rooms: list[str] = []
    for kind in LIVING_KINDS:
        if kind == "kids":
            n = _kids_rooms(p)
            rooms += ["детская"] * n
        elif required_mode(p, kind) == "room":
            rooms.append(ROOM_WORDS[kind])
    if _needs_living(p, plan):
        rooms.append("гостиная")
    have = plan.get("rooms_count") or 0
    if len(rooms) <= have:
        return None
    opts = []
    if p["household"]["kids_count"] >= 2 and p["spaces"]["kids_rooms"] != "shared":
        opts.append(
            {
                "id": "kids_shared",
                "label": "Одна детская на всех детей",
                "patch": {"spaces.kids_rooms": "shared"},
            }
        )
    if required_mode(p, "office") == "room":
        opts.append(
            {
                "id": "office_zone",
                "label": "Рабочее место зоной в другой комнате",
                "patch": {"spaces.required.office": "zone"},
            }
        )
    if required_mode(p, "guest") == "room":
        opts.append(
            {
                "id": "guest_zone",
                "label": "Гостям раскладной диван",
                "patch": {"spaces.required.guest": "zone"},
            }
        )
    if "гостиная" in rooms and required_mode(p, "bedroom_parents") == "room":
        opts.append(
            {
                "id": "parents_in_living",
                "label": "Спальня родителей в гостиной, за перегородкой или шкафом",
                "patch": {"spaces.required.bedroom_parents": "zone"},
            }
        )
    listing = ", ".join(rooms)
    return _conflict(
        "bedrooms",
        "conflict",
        "Комнат меньше, чем нужно",
        f"Нужно отдельных комнат: {len(rooms)} ({listing}), а жилых комнат в плане: {have}.",
        "Стены мы не сносим и не переносим, поэтому лишнюю комнату можно получить только "
        "зонированием или лёгкой перегородкой.",
        [*opts[:2], DESIGNER],
    )


def rule_spaces_area(p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]) -> Conflict | None:
    t = T()
    need = t["base_min_m2"] + (t["living_min_m2"] if _needs_living(p, plan) else 0)
    aux = []
    for r in p["spaces"]["required"]:
        if r["mode"] != "room":
            continue
        k = r["type"]
        n = _kids_rooms(p) if k == "kids" else 1
        need += t["space_min_m2"].get(k, 0) * n
        if k in ("wardrobe", "laundry", "storage", "sport", "guest", "office"):
            aux.append(k)
    area = plan.get("area") or 0
    if not area or need <= area or not aux:
        return None
    patch = {f"spaces.required.{k}": "zone" for k in aux}
    names = {
        "wardrobe": "гардеробная",
        "laundry": "постирочная",
        "storage": "кладовая",
        "sport": "спортзона",
        "guest": "гостевая",
        "office": "кабинет",
    }
    return _conflict(
        "spaces_area",
        "conflict",
        "Отдельные помещения не помещаются",
        f"Нужные помещения по минимальным размерам занимают около {need:.0f} м², "
        f"а в квартире {area:.0f} м².",
        "Отдельная комната всегда больше зоны: нужны проход, дверь и стены.",
        [
            {
                "id": "aux_zones",
                "label": "Сделать зонами: " + ", ".join(names[k] for k in aux),
                "patch": patch,
            },
            DESIGNER,
        ],
    )


def rule_small_bedroom(
    p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]
) -> Conflict | None:
    t = T()
    if p["household"]["adults_count"] < 2:
        return None
    beds = [r for r in m.rooms if r.type == "bedroom"]
    if not beds or max(r.area_m2 or 0 for r in beds) >= t["bedroom_two_min_m2"]:
        return None
    big = max(r.area_m2 or 0 for r in beds)
    return _conflict(
        "small_bedroom",
        "warning",
        "Спальня маленькая для двоих",
        f"Самая большая спальня {big:.1f} м², а на двоих нужно от {t['bedroom_two_min_m2']} м².",
        "По СП 54.13330.2022 спальня на двух человек не меньше 10 м². В меньшей "
        "комнате кровать 160-180 см оставит узкие проходы.",
        [
            {
                "id": "bed_140",
                "label": "Кровать 140 см",
                "patch": {"bedroom.bed_width": 1400, "bedroom.bed_access": "one_side"},
            },
            DESIGNER,
        ],
    )


def rule_crowding(p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]) -> Conflict | None:
    n = len(p["household"]["people"])
    area = plan.get("area") or 0
    limit = T()["area_per_person_m2"]
    if not n or not area or area / n >= limit:
        return None
    return _conflict(
        "crowding",
        "warning",
        "Будет тесно",
        f"На каждого жильца {area / n:.1f} м², комфортно от {limit} м².",
        "Проект сделаем, но придётся жертвовать местом: компактная мебель, хранение до "
        "потолка, трансформеры.",
        [{"id": "ok", "label": "Понятно, продолжаем", "patch": {}}],
    )


def rule_open_kitchen(
    p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]
) -> Conflict | None:
    if not plan.get("has_kitchen_living") or p["spaces"]["kitchen_type"] != "separate":
        return None
    opts = []
    if p["spaces"]["partitions_allowed"] != "no":
        opts.append(
            {
                "id": "partition",
                "label": "Отделить кухню лёгкой перегородкой",
                "patch": {"spaces.kitchen_type": "separate_partition"},
            }
        )
    opts.append(
        {
            "id": "zoning",
            "label": "Оставить открытой, разделить мебелью и светом",
            "patch": {"spaces.kitchen_type": "zoned"},
        }
    )
    return _conflict(
        "open_kitchen",
        "conflict",
        "Кухня в плане открытая",
        "Вы хотите отдельную кухню, а в плане она объединена с гостиной.",
        "Стены мы не возводим капитально: отдельную кухню можно сделать только лёгкой "
        "перегородкой.",
        [*opts, DESIGNER],
    )


def _riser_distance(m: ApartmentModel, kinds: set[str]) -> float | None:
    polys = [Polygon([(q.x, q.y) for q in r.polygon]) for r in m.rooms if r.type in kinds]
    risers = [f for f in m.fixed if f.type == "riser_sewer"]
    if not polys or not risers:
        return None
    return min(poly.distance(SPoint(f.position.x, f.position.y)) for poly in polys for f in risers)


def rule_washer_kitchen(
    p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]
) -> Conflict | None:
    if p["laundry"]["washer_place"] != "kitchen":
        return None
    d = _riser_distance(m, {"kitchen", "kitchen_living"})
    if d is not None and d <= T()["washer_riser_max_mm"]:
        return None
    return _conflict(
        "washer_kitchen",
        "conflict",
        "Стиральной машине на кухне далеко до стояка",
        "Рядом с кухней нет стояка канализации ближе 3 м.",
        "Слив без уклона забивается. Дальше 3 м от стояка машине нужен насос, а это шум и "
        "ещё одна точка поломки.",
        [
            {
                "id": "washer_bathroom",
                "label": "Поставить машину в санузел",
                "patch": {"laundry.washer_place": "bathroom"},
            },
            {
                "id": "washer_pump",
                "label": "Оставить на кухне с насосом",
                "patch": {"laundry.washer_pump": True},
            },
            DESIGNER,
        ],
    )


def rule_furniture_budget(
    p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]
) -> Conflict | None:
    t = T()
    b = p["budget"]
    top = t["furniture_budget_max"].get(b.get("furniture"))
    area = plan.get("area") or 0
    tier = b.get("tier")
    if top is None or not area or tier not in t["furniture_rub_per_m2"]:
        return None
    need = t["furniture_rub_per_m2"][tier] * area
    if top >= need:
        return None
    opts = []
    if tier in TIER_DOWN:
        low = TIER_DOWN[tier]
        opts.append(
            {
                "id": "tier_down",
                "label": f"Уровень мебели «{TIER_LABEL[low]}»",
                "patch": {"budget.tier": low},
            }
        )
    opts.append(
        {
            "id": "save_decor",
            "label": "Начать с главного, декор и часть техники потом",
            "patch": {"budget.phased": True},
        }
    )
    return _conflict(
        "furniture_budget",
        "conflict",
        "Бюджета на мебель может не хватить",
        f"На уровень «{TIER_LABEL[tier]}» для {area:.0f} м² нужно от "
        f"{need / 1_000_000:.1f} млн ₽, а выбран бюджет до {top / 1_000_000:.1f} млн ₽.",
        "Это грубый ориентир по рублям на квадратный метр, точную сумму покажет спецификация "
        "в проекте.",
        [*opts, DESIGNER][:3],
    )


def rule_palette_size(
    p: dict[str, Any], m: ApartmentModel, plan: dict[str, Any]
) -> Conflict | None:
    pal = p["style"]["palette"]
    limit = T()["palette_max"]
    if len(pal) <= limit:
        return None
    return _conflict(
        "palette_size",
        "warning",
        "Слишком много основных цветов",
        f"Выбрано {len(pal)} цветов, в интерьере работает до {limit}.",
        "Больше пяти основных цветов спорят друг с другом.",
        [
            {"id": "first5", "label": "Оставить первые 5", "patch": {"style.palette": pal[:limit]}},
            DESIGNER,
        ],
    )


RULES: list[Callable[[dict[str, Any], ApartmentModel, dict[str, Any]], Conflict | None]] = [
    rule_bedrooms,
    rule_spaces_area,
    rule_small_bedroom,
    rule_crowding,
    rule_open_kitchen,
    rule_washer_kitchen,
    rule_furniture_budget,
    rule_palette_size,
]


def check(profile: dict[str, Any], model: ApartmentModel, plan: dict[str, Any]) -> list[Conflict]:
    return [c for rule in RULES if (c := rule(profile, model, plan))]
