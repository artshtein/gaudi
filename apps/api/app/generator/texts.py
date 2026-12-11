"""Шаг 10 пайплайна: «что проверить по месту» и «почему так» (план G6, задача 3).

Код собирает факты из DesignModel и строит пункты по шаблонам. DeepSeek только переписывает их
понятнее: ответ принимается, если пунктов столько же и в тексте нет чисел, которых нет во входе
(docs/GENERATOR.md 5.1). Без сети, без бюджета или при чужом числе остаются шаблоны.
"""

import json
import re
from typing import Any

from pydantic import BaseModel

from app.generator.analyze import RoomPlan
from app.generator.catalog import entry, key_for
from app.generator.context import Context
from app.generator.design import Note
from app.generator.elevations import side_order
from app.generator.finish import wall_height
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


def facts(ctx: Context, plans: dict[str, RoomPlan], review_why: dict[str, str]) -> dict[str, Any]:
    """Всё, о чём можно писать: помещения, мебель у стен, инженерия, отделка. Только факты модели."""
    d, m = ctx.design, ctx.model
    title = {r.id: r.name for r in renamed(ctx).rooms}  # как на листе 5: по новой функции
    by_name = {r.name: r.id for r in m.rooms}
    rooms = []
    for rid, plan in plans.items():
        items = []
        for f in d.furniture:
            if f.room_id != rid or key_for(f.type) == "kitchen":
                continue
            n = _wall_no(plan, f.against_wall)
            items.append({"name": entry("furniture", key_for(f.type))["name"], "wall": n})
        rooms.append(
            {
                "id": rid,
                "name": title[rid],
                "type": plan.room.type,
                "ceiling_mm": wall_height(m, d, rid),
                "zones": list(
                    dict.fromkeys(
                        ZONE_WORDS.get(z.kind, z.kind) for z in d.zones if z.room_id == rid
                    )
                ),
                "items": items,
                "review": scrub(review_why.get(rid, "")),
            }
        )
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
        "thresholds": [
            f"«{title[x.room_id]}» и «{title.get(by_name.get(other, ''), other)}»"
            for x in d.floors
            if x.threshold and x.room_id in plans
            for other in re.findall(r"«([^»]+)»", x.threshold)
        ],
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
            f"Щит: проверить место и сечение ввода под {f['groups']} групп и "
            f"{f['sockets']} розеток проекта.",
        )
    )
    if f["warm"]:
        out.append(
            (
                "Инженерия",
                f"Тёплый пол ({', '.join(f['warm'])}): отдельная линия от щита и "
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
        if r["review"]:
            parts.append(r["review"].rstrip(".") + ".")
        out[r["id"]] = " ".join(parts)
    return out


def numbers_ok(text: str, src: dict[str, Any]) -> bool:
    """В тексте нет чисел, которых нет во входе (2,8 м при 2590 мм во входе отклоняется)."""
    allowed = {n.replace(",", ".") for n in NUMBER.findall(json.dumps(src, ensure_ascii=False))}
    return all(n.replace(",", ".") in allowed for n in NUMBER.findall(text))


def _clean(text: str) -> str:
    return text.replace(" — ", ", ").replace("—", "-").strip()


def run(
    ctx: Context, plans: dict[str, RoomPlan], review_why: dict[str, str], llm: LlmClient
) -> None:
    f = facts(ctx, plans, review_why)
    items, whys = site_checks(f), why(f)
    checks = [t for _, t in items]
    src = {"facts": f, "checks": checks, "why": whys}
    ans = llm.ask("site_texts", "fast", SYSTEM, src, Rewrite)
    if (
        ans is not None
        and len(ans.checks) == len(checks)
        and set(ans.why) == set(whys)
        and all(numbers_ok(t, src) for t in [*ans.checks, *ans.why.values()])
    ):
        checks = [_clean(t) for t in ans.checks]
        whys = {k: _clean(v) for k, v in ans.why.items()}
    ctx.design.site_checks = [f"{sec}: {t}" for (sec, _), t in zip(items, checks, strict=True)]
    names = {r["id"]: r["name"] for r in f["rooms"]}
    ctx.design.notes += [Note(sheet=SITE_SHEET, text=f"{names[k]}: {v}") for k, v in whys.items()]
