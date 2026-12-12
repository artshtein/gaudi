"""Проверка связи с DeepSeek и запись фикстур replay (make llm-record): смоук, ревью расстановки
и тексты листа 31 (site_texts).

Нужен DEEPSEEK_API_KEY в apps/api/.env. Данные вымышленные, без ПДн.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from pydantic import BaseModel

from app.core.config import get_settings
from app.generator import review, texts
from app.generator.cases import review_sample, texts_sample
from app.llm.client import LlmClient


class WallPick(BaseModel):
    wall: str
    why: str


def main() -> int:
    s = get_settings().model_copy(update={"llm_provider": "deepseek", "llm_record": True})
    if not s.deepseek_api_key:
        print("нет DEEPSEEK_API_KEY в apps/api/.env")
        return 1
    c = LlmClient(s)
    ans = c.ask(
        "smoke_bed_wall",
        "fast",
        "Ты помощник дизайнера интерьера. Выбери стену для изголовья кровати из списка "
        'вариантов. Схема ответа: {"wall": "<id из списка>", "why": "<до 200 знаков>"}.',
        {
            "room": {"type": "bedroom", "w_mm": 3000, "d_mm": 3600},
            "bed_mm": [1600, 2000],
            "variants": [
                {"id": "w_left", "len_mm": 3600, "has": []},
                {"id": "w_window", "len_mm": 3000, "has": ["окно 1500"]},
                {"id": "w_door", "len_mm": 3000, "has": ["дверь 800 у угла"]},
            ],
        },
        WallPick,
    )
    print(ans, f"токенов {c.used_tokens}")
    if not ans or ans.wall not in {"w_left", "w_window", "w_door"}:
        return 1
    # фикстура ревью расстановки: спальня demo-2k-54, только геометрия
    plan, variants = review_sample()
    idx, why = review.pick(plan, variants, c)
    print(f"ревью: вариант {idx}: {why}", f"токенов {c.used_tokens}")
    if not why:
        return 1
    # фикстура переписывания текстов листа 31: шаблоны demo-2k-54 с псевдонимами помещений
    ctx, plans = texts_sample()
    before = c.calls
    texts.run(ctx, plans, {}, c)
    print(f"тексты листа 31: {len(ctx.design.site_checks)} пунктов", f"токенов {c.used_tokens}")
    return 0 if c.calls > before else 1


if __name__ == "__main__":
    sys.exit(main())
