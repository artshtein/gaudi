"""Шаг 10 пайплайна: «что проверить по месту» и «почему так» (план G6, задача 3).

Код собирает факты из DesignModel и строит пункты по шаблонам. DeepSeek только переписывает их
понятнее: пунктов должно быть столько же, а пункт принимается, если в нём нет чисел, которых не
было в этом же пункте на входе (docs/GENERATOR.md 5.1). Непринятый пункт остаётся шаблоном. Названия помещений уходят в LLM псевдонимами
(«Помещение А»), их мог набрать клиент. Без сети и бюджета остаются шаблоны.
"""

import json
import re
from typing import Any

from pydantic import BaseModel

from app.generator.analyze import RoomPlan
from app.generator.catalog import entry, key_for
from app.generator.checks import DOUBLE_BEDS, hard
from app.generator.context import Context
from app.generator.design import Note
from app.generator.elevations import side_order
from app.generator.finish import wall_height
from app.generator.rules import rule
from app.generator.sheets.zones import ZONE_NAMES, renamed
from app.generator.sockets import BATH_ROOMS
from app.llm.client import LlmClient
from app.llm.payload import scrub

NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
SITE_SHEET = "31"
SYSTEM = (
    "Ты редактор дизайн-проекта квартиры. Перепиши пункты понятным языком для владельца квартиры "
    "и прораба: коротко, на «вы», без канцелярита и без длинного тире. Не добавляй фактов, "
    "советов и чисел, которых нет во входе; числа и единицы переноси как есть. Порядок и число "
    'пунктов не меняй. Схема ответа: {"checks": ["..."], "why": {"<room_id>": "..."}}.'
)
ZONE_WORDS = {k: v.lower() for k, v in ZONE_NAMES.items()}
# стороны света в ответе ревью шага 5: на листах стены пронумерованы от двери, такой текст не берём
CARDINAL = re.compile(r"(?i:север|южн|\bюг|восто[кч]|запад)|\b[NESW]\b")
ALIAS_LETTERS = "АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЭЮЯ"


class Rewrite(BaseModel):
    checks: list[str]
    why: dict[str, str]


def _wall_no(plan: RoomPlan, wall_id: str | None) -> int | None:
    if wall_id is None:
        return None
    for side, wid in plan.wall_ids.items():
        if wid == wall_id:
            order = side_order(plan)
            return order.index(side) + 1 if side in order else None
    return None


def plural(n: int, one: str, few: str, many: str) -> str:
    """Согласование с числом: 1 розетка, 2 розетки, 5 розеток."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def reasons(ctx: Context, plan: RoomPlan, bad: set[str]) -> list[str]:
    """Почему так: правила расстановки, которые код проверил для этой комнаты (checks.hard).
    В комнате с нарушением ничего не утверждаем."""
    rid, d = plan.room.id, ctx.design
    if rid in bad:
        return []
    mine = [f for f in d.furniture if f.room_id == rid]
    out = []
    if any(f.type in DOUBLE_BEDS for f in mine):
        side, foot = rule("placement", "bed.side_clear"), rule("placement", "bed.foot_clear")
        out.append(f"к кровати подходы по бокам не меньше {side} мм и {foot} мм у изножья")
    tall = int(rule("placement", "window.furniture_max_h"))
    if plan.window_zones and any(f.size.h > tall and f.type != "kitchen_tall" for f in mine):
        out.append("высокая мебель не закрывает окна")
    if any(f.type == "kitchen_hob" for f in mine) and d.kitchen:
        need = rule("placement", "kitchen.sink_hob_min")
        out.append(
            f"между мойкой и плитой не меньше {need} мм столешницы, плита не в углу и не у окна"
        )
    if plan.door_zones and mine:
        out.append("зона открывания двери свободна, от двери есть проход к мебели")
    return out


def _review(text: str, room: dict[str, Any]) -> str:
    """Объяснение ревью шага 5 (ответ LLM) берём, только если в нём нет сторон света и чисел,
    которых нет в фактах комнаты."""
    text = scrub(text).strip()
    if not text or CARDINAL.search(text) or not numbers_ok(text, room):
        return ""
    return text


def _pairs(
    d: Any, plans: dict[str, RoomPlan], title: dict[str, str], by_name: dict[str, str]
) -> list[str]:
    """Стыки покрытий: пары помещений без повторов (по id), одинаковые названия с номером."""
    label, seen = {}, dict[str, int]()
    for rid in plans:
        seen[title[rid]] = seen.get(title[rid], 0) + 1
        label[rid] = title[rid] if seen[title[rid]] == 1 else f"{title[rid]} ({seen[title[rid]]})"
    out: dict[frozenset[str], str] = {}
    for x in d.floors:
        if not x.threshold or x.room_id not in plans:
            continue
        for other in re.findall(r"«([^»]+)»", x.threshold):
            oid = by_name.get(other, other)
            key = frozenset((x.room_id, oid))
            out.setdefault(key, f"«{label[x.room_id]}» и «{label.get(oid, title.get(oid, other))}»")
    return list(out.values())


def facts(ctx: Context, plans: dict[str, RoomPlan], review_why: dict[str, str]) -> dict[str, Any]:
    """Всё, о чём можно писать: помещения, мебель у стен, инженерия, отделка. Только факты модели."""
    d, m = ctx.design, ctx.model
    title = {r.id: r.name for r in renamed(ctx).rooms}  # как на листе 5: по новой функции
    by_name = {r.name: r.id for r in m.rooms}
    bad = {v.room_id for v in hard(d, plans, ctx) if not v.todo}
    rooms = []
    for rid, plan in plans.items():
        items = []
        for f in d.furniture:
            if f.room_id != rid or key_for(f.type) == "kitchen":
                continue
            n = _wall_no(plan, f.against_wall)
            items.append({"name": entry("furniture", key_for(f.type))["name"], "wall": n})
        room: dict[str, Any] = {
            "id": rid,
            "name": title[rid],
            "type": plan.room.type,
            "ceiling_mm": wall_height(m, d, rid),
            "zones": list(
                dict.fromkeys(ZONE_WORDS.get(z.kind, z.kind) for z in d.zones if z.room_id == rid)
            ),
            "items": items,
            "reasons": reasons(ctx, plan, bad),
        }
        room["review"] = _review(review_why.get(rid, ""), room)
        rooms.append(room)
    wet = [
        p
        for p in plans.values()
        if p.room.type in BATH_ROOMS or p.room.type in ("kitchen", "kitchen_living")
    ]
    return {
        "rooms": rooms,
        "no_riser": [
            title[p.room.id]
            for p in wet
            if p.sewer is None and any(x.room_id == p.room.id for x in d.plumbing)
        ],
        "risers": [title[p.room.id] for p in wet if p.sewer is not None],
        "warm": [title[w.room_id] for w in d.warm_floors if w.room_id in title],
        "thresholds": _pairs(d, plans, title, by_name),
        "kitchen": {"layout": d.kitchen.layout, "length_mm": sum(x.w for x in d.kitchen.run)}
        if d.kitchen
        else None,
        "groups": len(d.electric.groups),
        "sockets": sum(s.count for s in d.electric.sockets),
        "tiles": sorted({w.material for w in d.walls_finish if w.zone in ("tile", "backsplash")}),
        "ncs": sorted({w.color.code for w in d.walls_finish if w.color and w.color.code}),
    }


def site_checks(f: dict[str, Any]) -> list[tuple[str, str]]:
    """Пункты «что проверить по месту»: (раздел, текст); разделы замеры, инженерия, отделка."""
    heights = ", ".join(str(h) for h in sorted({r["ceiling_mm"] for r in f["rooms"]}))
    out = [
        (
            "Замеры",
            "Перемерить длины стен и диагонали комнат до заказа кухни и шкафов: мебель "
            "рассчитана по обмеру.",
        ),
        (
            "Замеры",
            f"Высота до потолка от чистого пола в проекте {heights} мм. Если стяжка выйдет "
            "толще, пересчитать отметки потолков и высоту шкафов.",
        ),
    ]
    for name in f["risers"]:
        out.append(
            (
                "Инженерия",
                f"«{name}»: выпуски сантехники привязаны к стояку, проверить его "
                "положение и уклон до выпусков.",
            )
        )
    for name in f["no_riser"]:
        out.append(
            (
                "Инженерия",
                f"«{name}»: стояк в обмере не отмечен, найти его и проверить привязку сантехники.",
            )
        )
    if f["kitchen"]:
        out.append(
            (
                "Инженерия",
                f"Кухня длиной {f['kitchen']['length_mm']} мм: проверить вентканал "
                "для вытяжки и место выводов воды под мойкой до заказа гарнитура.",
            )
        )
    out.append(
        (
            "Инженерия",
            f"Щит: место под {f['groups']} "
            f"{plural(f['groups'], 'автомат', 'автомата', 'автоматов')} групп проекта и "
            "выделенную мощность квартиры уточнить до разводки.",
        )
    )
    if f["warm"]:
        out.append(
            (
                "Инженерия",
                f"Тёплый пол ({', '.join(f'«{w}»' for w in f['warm'])}): отдельная линия от щита и "
                "место терморегулятора.",
            )
        )
    if f["tiles"]:
        out.append(
            (
                "Отделка",
                f"Под плитку ({'; '.join(f['tiles'])}) выровнять стены и проверить "
                "их правилом до укладки.",
            )
        )
    if f["thresholds"]:
        pairs = ", ".join(f["thresholds"])
        out.append(
            (
                "Отделка",
                f"Стыки разных покрытий у дверей: {pairs}. Уровень основания "
                "выставить до укладки, чтобы покрытия сошлись в одну плоскость.",
            )
        )
    if f["ncs"]:
        out.append(
            (
                "Отделка",
                f"Цвета {', '.join(f['ncs'])} сверить по веерам при дневном свете "
                "перед покупкой краски.",
            )
        )
    return out


def why(f: dict[str, Any]) -> dict[str, str]:
    """«Почему так» по помещениям: что где стоит и объяснение выбора варианта, если оно есть."""
    out: dict[str, str] = {}
    for r in f["rooms"]:
        if not r["items"] and not r["zones"]:
            continue
        parts = []
        if r["zones"]:
            parts.append("Зоны: " + ", ".join(r["zones"]) + ".")
        walls = [f"{x['name']} у стены {x['wall']}" for x in r["items"] if x["wall"]]
        if walls:
            line = ", ".join(dict.fromkeys(walls))
            parts.append(line[0].upper() + line[1:] + ".")
        if r["reasons"]:
            parts.append("Так, потому что " + "; ".join(r["reasons"]) + ".")
        if r["review"]:
            parts.append(r["review"].rstrip(".") + ".")
        out[r["id"]] = " ".join(parts)
    return out


def _nums(text: str) -> set[str]:
    return {n.replace(",", ".") for n in NUMBER.findall(text)}


def numbers_ok(text: str, src: Any) -> bool:
    """В тексте нет чисел, которых нет во входе (2,8 м при 2590 мм во входе отклоняется)."""
    return _nums(text) <= _nums(
        src if isinstance(src, str) else json.dumps(src, ensure_ascii=False)
    )


def _clean(text: str) -> str:
    return text.replace(" — ", ", ").replace("—", "-").strip()


def aliases(names: list[str]) -> dict[str, str]:
    """Название помещения -> «Помещение А»: в LLM названия не уходят, их мог набрать клиент."""
    uniq = sorted({n for n in names if n}, key=lambda n: (-len(n), n))
    return {
        n: f"Помещение {ALIAS_LETTERS[i % len(ALIAS_LETTERS)]}{'' if i < len(ALIAS_LETTERS) else i}"
        for i, n in enumerate(uniq)
    }


def _swap(text: str, mapping: dict[str, str]) -> str:
    """Названия помещений в шаблонах стоят в «»: меняем только их, «Детская кровать» не трогаем."""
    for a, b in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(f"«{a}»", f"«{b}»").replace(f"«{a} (", f"«{b} (")
    return text


# псевдоним, который остался в тексте, в том числе просклонённый: «в Помещении Д»
ALIAS = re.compile(r"\b[Пп]омещени[а-я]{1,3} [А-Я]\b")


def _same(new: str, old: str, names: list[str]) -> bool:
    """Переписанный пункт: не пустой, чисел не больше, чем было, все псевдонимы на месте."""
    return (
        bool(new.strip())
        and numbers_ok(new, old)
        and all(f"«{n}»" in new or f"«{n} (" in new for n in names if f"«{n}" in old)
    )


def run(
    ctx: Context, plans: dict[str, RoomPlan], review_why: dict[str, str], llm: LlmClient
) -> None:
    f = facts(ctx, plans, review_why)
    items, whys = site_checks(f), why(f)
    checks = [t for _, t in items]
    real = [r["name"] for r in f["rooms"]] + [r.name for r in ctx.model.rooms]
    fake = aliases(real)
    back = {v: k for k, v in fake.items()}
    a_checks = [_swap(t, fake) for t in checks]
    a_whys = {k: _swap(v, fake) for k, v in whys.items()}
    ans = llm.ask("site_texts", "fast", SYSTEM, {"checks": a_checks, "why": a_whys}, Rewrite)
    tags = list(back)
    if ans is not None:
        # пункты принимаются по одному: из-за одной просклонённой метки не теряем весь лист
        def pick(new: str, masked: str, template: str) -> str:
            if not _same(new, masked, tags):
                return template
            text = _clean(_swap(new, back))
            return template if ALIAS.search(text) else text

        if len(ans.checks) == len(checks):  # иначе не понять, какой пункт переписан
            checks = [pick(n, m, t) for n, m, t in zip(ans.checks, a_checks, checks, strict=True)]
        whys = {k: pick(ans.why.get(k, ""), a_whys[k], v) for k, v in whys.items()}
    ctx.design.site_checks = [f"{sec}: {t}" for (sec, _), t in zip(items, checks, strict=True)]
    names = {r["id"]: r["name"] for r in f["rooms"]}
    seen: dict[str, int] = {}
    for k, v in whys.items():
        seen[names[k]] = seen.get(names[k], 0) + 1
        label = names[k] if seen[names[k]] == 1 else f"{names[k]} ({seen[names[k]]})"
        ctx.design.notes.append(Note(sheet=SITE_SHEET, text=f"{label}: {v}"))
