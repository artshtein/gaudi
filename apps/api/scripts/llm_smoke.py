"""Проверка связи с DeepSeek и запись фикстуры replay (make llm-record).

Нужен DEEPSEEK_API_KEY в apps/api/.env. Данные вымышленные, без ПДн.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from pydantic import BaseModel

from app.core.config import get_settings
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
    return 0 if ans and ans.wall in {"w_left", "w_window", "w_door"} else 1


if __name__ == "__main__":
    sys.exit(main())
