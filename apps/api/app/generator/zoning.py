"""Шаг 3 пайплайна: какие функции в какой комнате (docs/GENERATOR.md 3, D-020).

Каждая жилая комната получает одну главную функцию. Функции, которым комнаты не хватило,
становятся зонами в подходящей комнате. Варианты перебираются и оцениваются кодом;
если два лучших близки, выбор делает DeepSeek из перечисленных вариантов.
"""

from collections import Counter
from dataclasses import dataclass, field
from itertools import permutations
from typing import Any

from pydantic import BaseModel

from app.domain.apartment.model import Room
from app.generator.analyze import RoomPlan
from app.generator.context import Context
from app.generator.rules import rule
from app.llm.client import LlmClient

HABITABLE = ("bedroom", "kids", "living", "office")
TYPE_MATCH = {"bedroom": "sleep_parents", "kids": "kids", "living": "living", "office": "work"}
FIXED_FUNCTIONS = {
    "kitchen": ["kitchen", "dining"],
    "kitchen_living": ["kitchen", "dining", "living"],
    "hallway": ["entry"],
    "corridor": ["entry"],
    "bathroom": ["bath"],
    "bathroom_combined": ["bath"],
    "toilet": ["bath"],
    "laundry": ["laundry"],
    "storage": ["storage"],
    "wardrobe": ["storage"],
}
LABEL = {
    "sleep_parents": "спальня родителей",
    "sleep_elderly": "спальня старшего поколения",
    "kids": "детская",
    "living": "гостиная",
    "work": "рабочее место",
    "guest": "место для гостей",
    "sport": "спортзона",
    "kitchen": "кухня",
    "dining": "обеденная зона",
    "entry": "прихожая",
    "bath": "санузел",
    "laundry": "постирочная",
    "storage": "хранение",
}
SLEEP = ("sleep_parents", "sleep_elderly")


def labels(fns: list[str], profile: dict[str, Any]) -> list[str]:
    """Подписи функций помещения, первая даёт имя комнаты. «Спальня родителей» нужна только
    семье с детьми; если в комнате спят и взрослые, и старшее поколение, она просто спальня."""
    kids = int(profile.get("household", {}).get("kids_count") or 0)
    plain = {"sleep_parents"} if not kids else set()
    if all(f in fns for f in SLEEP):
        plain = set(SLEEP)
    return list(dict.fromkeys("спальня" if f in plain else LABEL.get(f, f) for f in fns))


# штрафы за функцию не в своей комнате (баллы); ключ: (функция, тип хозяина)
ZONE_PENALTY = {"sleep_parents": 40, "sleep_elderly": 60, "living": 30, "kids": 5}
TOP = 4


@dataclass
class Option:
    id: str
    rooms: dict[str, list[str]]  # room_id → функции, первая главная
    score: float
    why: str = ""
    notes: list[str] = field(default_factory=list)


def _required(profile: dict[str, Any]) -> dict[str, str]:
    return {s["type"]: s["mode"] for s in profile.get("spaces", {}).get("required", [])}


def wants(profile: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Функции, которым нужна своя комната (по убыванию важности), и функции-зоны."""
    hh = profile.get("household", {})
    req = _required(profile)
    adults = int(hh.get("adults_count") or 0)
    kids = int(hh.get("kids_count") or 0)
    elderly = int(hh.get("elderly_count") or 0)
    room: list[str] = []
    zone: list[str] = []

    def put(fn: str, mode: str | None, default: str = "room", n: int = 1) -> None:
        mode = mode or default
        if mode == "none":
            return
        (room if mode == "room" else zone).extend([fn] * n)

    if kids:
        separate = profile.get("spaces", {}).get("kids_rooms") == "separate"
        put("kids", req.get("kids"), n=kids if separate else 1)
    if adults:
        put("sleep_parents", req.get("bedroom_parents"))
    if elderly:
        put("sleep_elderly", None)
    put("living", None)
    workplaces = int(profile.get("lifestyle", {}).get("workplaces") or 0)
    put("work", req.get("office"), default="zone" if workplaces else "none")
    put("guest", req.get("guest"), default="none")
    put("sport", req.get("sport"), default="none")
    weights = {
        k: rule("needs", f"zoning.weights.{k}")
        for k in ("kids", "sleep_parents", "sleep_elderly", "living", "work", "guest")
    }
    room.sort(key=lambda f: -weights.get(f, 0))
    return room, zone


def _host(
    fn: str, rooms: dict[str, list[str]], by_id: dict[str, Room], kitchen_ok: str | None
) -> str:
    """Комната, куда функция встаёт зоной."""

    def first_with(main: str) -> str | None:
        return next((rid for rid, fs in rooms.items() if fs and fs[0] == main), None)

    order = {
        "living": ["kitchen_ok", "sleep_parents", "kids"],
        "sleep_parents": ["living", "work", "guest"],
        "sleep_elderly": ["living", "work", "guest"],
        "kids": ["kids", "living"],
        "work": ["sleep_parents", "living", "guest", "kids"],
        "guest": ["living", "work", "kids", "sleep_parents"],
        "sport": ["living", "kids", "sleep_parents", "work"],
    }.get(fn, ["living"])
    for main in order:
        if main == "kitchen_ok":
            if kitchen_ok:
                return kitchen_ok
            continue
        rid = first_with(main)
        if rid is None and main == "living":
            rid = next((r for r, fs in rooms.items() if "living" in fs), None)
        if rid:
            return rid
    habitable = [
        r for r in rooms if by_id[r].type in HABITABLE or by_id[r].type == "kitchen_living"
    ]
    return max(habitable or list(rooms), key=lambda r: by_id[r].area_m2 or 0)


def room_names(rooms: list[Room], main: dict[str, str]) -> dict[str, str]:
    """Имена помещений на листах и в замечаниях: по главной функции, одинаковые с номером.
    Без номера электрик не отличит розетки двух детских."""
    base = {
        r.id: main[r.id].capitalize() if r.id in main and r.type in HABITABLE else r.name
        for r in rooms
    }
    total, seen = Counter(base.values()), Counter[str]()
    out = {}
    for rid, name in base.items():
        seen[name] += 1
        out[rid] = f"{name} {seen[name]}" if total[name] > 1 else name
    return out


def options(ctx: Context, plans: dict[str, RoomPlan]) -> list[Option]:
    profile = ctx.profile
    by_id = {r.id: r for r in ctx.model.rooms}
    weights = {
        k: float(rule("needs", f"zoning.weights.{k}"))
        for k in ("kids", "sleep_parents", "sleep_elderly", "living", "work", "guest")
    }
    per_kid = float(rule("needs", "kids.room_per_kid_m2"))
    kitchen_min = float(rule("needs", "zoning.kitchen_living_min_m2"))
    kids_n = int(profile.get("household", {}).get("kids_count") or 0)

    base: dict[str, list[str]] = {}
    for r in ctx.model.rooms:
        if r.type in FIXED_FUNCTIONS:
            base[r.id] = list(FIXED_FUNCTIONS[r.type])
    if not base and not any(r.type in HABITABLE for r in ctx.model.rooms):
        return []  # у помещений не указан тип: распределять функции не по чему
    has_living = any("living" in fs for fs in base.values())
    kitchen_ok = next(
        (
            rid
            for rid, fs in base.items()
            if fs[0] == "kitchen"
            and by_id[rid].type == "kitchen"
            and (by_id[rid].area_m2 or 0) >= kitchen_min
        ),
        None,
    )

    want_room, want_zone = wants(profile)
    if has_living:
        want_room = [f for f in want_room if f != "living"]
    free = [r.id for r in ctx.model.rooms if r.type in HABITABLE]
    pool = want_room + [f for f in want_zone if f in ("work", "guest")]
    pool += ["guest"] * max(0, len(free) - len(pool))

    seen: set[tuple[tuple[str, str], ...]] = set()
    out: list[Option] = []
    for perm in permutations(pool, min(len(free), len(pool))):
        key = tuple(sorted(zip(free, perm, strict=False)))
        if key in seen:
            continue
        seen.add(key)
        rooms = {rid: list(fs) for rid, fs in base.items()}
        score = 0.0
        notes: list[str] = []
        for rid, fn in zip(free, perm, strict=False):
            rooms[rid] = [fn]
            r = by_id[rid]
            score += weights.get(fn, 0)
            if TYPE_MATCH.get(r.type) == fn:
                score += 5
            area = r.area_m2 or 0
            if fn == "living":
                score += 0.5 * area
            if fn == "kids":
                kids_here = 1 if want_room.count("kids") > 1 else max(kids_n, 1)
                if area < per_kid * kids_here:
                    score -= 10
        placed = list(perm)
        rest = list(want_room) + list(want_zone)
        for f in placed:
            if f in rest:
                rest.remove(f)
        for fn in rest:
            host = _host(fn, rooms, by_id, kitchen_ok)
            if fn not in rooms[host]:
                rooms[host].append(fn)
            if fn in want_room:
                score -= ZONE_PENALTY.get(fn, 0)
                if fn == "kids" and rooms[host][0] == "kids":
                    notes.append(f"дети вместе в одной детской «{by_id[host].name}»")
                else:
                    notes.append(
                        f"{labels([fn], profile)[0]} зоной в помещении «{by_id[host].name}»"
                    )
        notes = list(dict.fromkeys(notes))
        out.append(Option(id="", rooms=rooms, score=round(score, 1), notes=notes))

    out.sort(key=lambda o: (-o.score, sorted(o.rooms.items())))
    out = out[:TOP] or [Option(id="", rooms=base, score=0.0)]
    for i, o in enumerate(out):
        o.id = f"z{i + 1}"
        o.why = describe(o, by_id, profile)
    return out


def describe(o: Option, by_id: dict[str, Room], profile: dict[str, Any]) -> str:
    parts = []
    for rid, fs in o.rooms.items():
        r = by_id[rid]
        if r.type in HABITABLE or r.type in ("kitchen", "kitchen_living"):
            parts.append(f"{r.name}: {', '.join(labels(fs, profile))}")
    return "; ".join(parts)


class ZoningPick(BaseModel):
    id: str
    why: str = ""


SYSTEM = (
    "Ты дизайнер интерьера массовых квартир. Тебе дают состав семьи и несколько вариантов "
    "распределения функций по комнатам, уже проверенных по нормам. Выбери один вариант, "
    "удобный этой семье. Не придумывай новых вариантов. "
    'Схема ответа: {"id": "<id из списка>", "why": "<до 300 знаков по-русски>"}.'
)


def choose(opts: list[Option], ctx: Context, llm: LlmClient) -> tuple[Option, str, bool]:
    """Вариант, объяснение и признак того, что выбирала модель."""
    best = opts[0]
    ratio = float(rule("needs", "zoning.close_ratio"))
    close = [o for o in opts if best.score <= 0 or o.score >= ratio * best.score]
    if len(close) < 2:
        return best, best.why, False
    by_id = {r.id: r for r in ctx.model.rooms}
    hh = ctx.profile.get("household", {})
    user = {
        "family": {
            "adults": hh.get("adults_count"),
            "kids_ages": [p.get("age") for p in hh.get("people", []) if p.get("role") == "child"],
            "elderly": hh.get("elderly_count"),
            "pets": hh.get("pets", []),
        },
        "lifestyle": {
            k: ctx.profile.get("lifestyle", {}).get(k)
            for k in ("guests", "guests_overnight", "workplaces", "privacy")
        },
        "rooms": [
            {"name": r.name, "area_m2": r.area_m2}
            for r in ctx.model.rooms
            if r.type in HABITABLE or r.type in ("kitchen", "kitchen_living")
        ],
        "variants": [
            {"id": o.id, "plan": describe(o, by_id, ctx.profile), "notes": o.notes} for o in close
        ],
    }
    ans = llm.ask("zoning", "fast", SYSTEM, user, ZoningPick)
    picked = next((o for o in close if ans and o.id == ans.id), None)
    if picked is None or ans is None:
        return best, best.why, False
    return picked, ans.why.strip()[:300] or picked.why, True
