"""Страница PDF с планом квартиры (SPEC 5.3): в договоре или буклете это обычно не первый лист.

Клиент страницу подтверждает сам, здесь только предложение. Векторный лист оценивается числом
найденных стен, скан без векторов долей маски стен. Векторный план важнее любого скана: на фото
и рендерах тёмных пятен много, а стен из них не выйдет.
"""

import io
import logging
import time

import numpy as np
import pymupdf
from PIL import Image

from app.recognition.extract import extract, is_vector
from app.recognition.raster import classic_wall_mask
from app.recognition.scale import find_scale, guess_scale
from app.recognition.walls import detect_walls

log = logging.getLogger(__name__)
BUDGET_S = 3.0  # считается внутри запроса загрузки: не успели, значит без остальных страниц
MIN_WALLS = 4  # меньше стен не бывает даже у студии: это рамка таблицы или логотип
SCAN_PX = 1400  # морфология маски рассчитана на линии такого листа
# доля маски стен у плана на скане; больше бывает у фотографий и рендеров
SCAN_SHARE = (0.008, 0.15)


def _vector_walls(pdf: bytes, page: int) -> int:
    prims = extract(pdf, page)
    scale = find_scale(prims)
    if scale.source == "none":
        scale = guess_scale(prims)
    return 0 if scale.source == "none" else len(detect_walls(prims, scale))


def _scan_share(pdf: bytes, page: int) -> float:
    with pymupdf.open("pdf", pdf) as doc:
        p = doc[page]
        z = SCAN_PX / max(p.rect.width, p.rect.height)
        png = p.get_pixmap(matrix=pymupdf.Matrix(z, z)).tobytes("png")
    mask = classic_wall_mask(Image.open(io.BytesIO(png)).convert("L"))
    share = float((np.asarray(mask) > 0).mean())
    return share if SCAN_SHARE[0] <= share <= SCAN_SHARE[1] else 0.0


def suggest_page(pdf: bytes, pages: int, budget_s: float = BUDGET_S) -> int | None:
    """Номер страницы с планом или None, если ни одна на него не похожа. Ошибка на странице
    пропускает только её. При равенстве берётся первая."""
    end = time.monotonic() + budget_s
    walls: dict[int, int] = {}
    scans: list[int] = []
    for i in range(pages):
        if time.monotonic() > end:
            break
        try:
            if is_vector(pdf, i):
                walls[i] = _vector_walls(pdf, i)
            else:
                scans.append(i)
        except Exception:
            log.warning("suggest_page: страница %d не разобрана", i, exc_info=True)
    if walls and max(walls.values()) >= MIN_WALLS:
        return max(walls, key=lambda i: (walls[i], -i))
    shares: dict[int, float] = {}
    for i in scans:
        if time.monotonic() > end:
            break
        try:
            shares[i] = _scan_share(pdf, i)
        except Exception:
            log.warning("suggest_page: скан %d не разобран", i, exc_info=True)
    if shares and max(shares.values()) > 0:
        return max(shares, key=lambda i: (shares[i], -i))
    return None
