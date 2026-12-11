"""Ревью расстановки моделью (docs/GENERATOR.md 5.2): выбор из трёх лучших вариантов.

Модель видит только геометрию комнаты и словесное описание вариантов, без данных клиента.
Без сети или при невалидном ответе берём вариант 0 (лучший по оценке решателя).
"""

from pydantic import BaseModel

from app.generator.analyze import RoomPlan
from app.generator.checks import names
from app.generator.geom import to_side
from app.generator.place import Variant
from app.llm.client import LlmClient

TOP = 3
# где выбор зависит от образа жизни; в санузле, прихожей, кладовой и кухне хватает оценки решателя
REVIEWED = ("bedroom", "kids", "living", "office", "kitchen_living")
SYSTEM = (
    "Ты опытный дизайнер интерьера. Тебе дают помещение и до трёх вариантов расстановки "
    "мебели. Все варианты проходят нормы (проходы, двери, окна), выбери тот, где удобнее "
    "жить: изголовье кровати не под окном и от кровати видна дверь, свет падает на рабочий "
    "стол слева, диван смотрит на ТВ, а не ТВ на окно, шкаф ближе к двери, путь от двери "
    "не петляет. Стены: N верх плана, E право, S низ, W лево; from_corner_mm отсчитан по "
    "часовой стрелке от угла стены. "
    'Схема ответа: {"id": <номер варианта из списка>, "why": "<до 200 знаков по-русски, '
    'для клиента, без канцелярита и без длинного тире>"}.'
)


class ReviewPick(BaseModel):
    id: int
    why: str


def _wall(plan: RoomPlan, side: str | None) -> str:
    if side is None:
        return "свободно в комнате"
    kinds = {g.kind for g in plan.gaps if g.side == side}
    has = []
    if "window" in kinds or "balcony_door" in kinds:
        has.append("окно")
    if "door" in kinds:
        has.append("дверь")
    return f"{side}, " + (" и ".join(has) if has else "глухая")


def describe(plan: RoomPlan, v: Variant) -> list[dict[str, object]]:
    """Вариант словами и числами: предмет, стена, отступ от угла, размер."""
    labels = names()
    out: list[dict[str, object]] = []
    for p in v.placements:
        if p.type == "kitchen":
            out.append({"item": "кухонный гарнитур", "layout": getattr(p.ref, "layout", "")})
            continue
        if not p.parts:
            r = p.clears[0] if p.clears else None
            if r is not None:
                out.append({"item": f"свободная зона {p.type}", "w_mm": r.w, "d_mm": r.h})
            continue
        main = max(p.parts, key=lambda t: t[1].area)[1]
        item: dict[str, object] = {
            "item": labels.get(p.type, p.type),
            "wall": _wall(plan, p.side),
            "w_mm": main.w,
            "d_mm": main.h,
        }
        if p.side is not None:
            item["from_corner_mm"] = min(
                to_side(plan.rect, p.side, (main.x0, main.y0)),
                to_side(plan.rect, p.side, (main.x1, main.y1)),
            )
        out.append(item)
    return out


def room_payload(plan: RoomPlan, variants: list[Variant]) -> dict[str, object]:
    return {
        "room": {
            "type": plan.room.type,
            "w_mm": plan.rect.w,
            "d_mm": plan.rect.h,
            "openings": [
                {"kind": g.kind, "wall": g.side, "from_mm": g.t0, "to_mm": g.t1} for g in plan.gaps
            ],
        },
        "variants": [
            {"id": i, "score": round(v.score), "items": describe(plan, v)}
            for i, v in enumerate(variants)
        ],
    }


def pick(plan: RoomPlan, variants: list[Variant], llm: LlmClient) -> tuple[int, str]:
    """Номер выбранного варианта и объяснение. (0, "") если выбирать не из чего или модель молчит."""
    top = variants[:TOP]
    if len(top) < 2 or plan.room.type not in REVIEWED:
        return 0, ""
    ans = llm.ask("furnish_review", "fast", SYSTEM, room_payload(plan, top), ReviewPick)
    if ans is None or not 0 <= ans.id < len(top):
        return 0, ""
    return ans.id, ans.why.replace(" — ", ", ").replace("—", "-").strip()[:300]
