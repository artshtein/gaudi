"""Качество снимка плана (SPEC 2 и 5.3): маленький, тёмный, смазанный, снят под углом.

Замечания не меняют распознавание, а подсказывают клиенту переснять план, пока его смотрит
инженер. Пороги подобраны на листах тестового набора: чистые листы и наклон скана их не
задевают, перекос от 8 % ширины и размытие от 5 px на 2000 px видны.
"""

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

MIN_SIDE_PX = 700  # большая сторона меньше: цифры размеров не прочитать
DARK_MEDIAN = 90  # бумага на нормальном снимке светлее
SHARP_PX = 1200
EDGE_MIN = 12  # слабее это шум бумаги
EDGE_COUNT = 500  # краёв меньше: пустой лист, резкость не оценить
SHARP_MIN = 85.0  # сила самых резких краёв при полном контрасте; годные листы набора от 227
TILT_PX = 700
TILT_MAX_DEG, TILT_STEP_DEG = 12.0, 0.5
TILT_DIFF_DEG = 5.0  # линии на разных краях снимка расходятся сильнее: снято под углом
INK = 170

SMALL = {
    "code": "photo_small",
    "element_id": None,
    "text": "Картинка маленькая, размеры на ней не прочитать. Найдите файл крупнее.",
}
DARK = {
    "code": "photo_dark",
    "element_id": None,
    "text": "Снимок тёмный. Переснимите план при дневном свете.",
}
BLURRY = {
    "code": "photo_blurry",
    "element_id": None,
    "text": "Снимок нерезкий. Переснимите план и не двигайте телефон.",
}
TILTED = {
    "code": "photo_tilted",
    "element_id": None,
    "text": "План снят под углом. Переснимите его ровно сверху.",
}
CODES = {i["code"] for i in (SMALL, DARK, BLURRY, TILTED)}


def _sharpness(img: Image.Image) -> float | None:
    im = img.copy()
    im.thumbnail((SHARP_PX, SHARP_PX))
    a = np.asarray(im).astype(float)
    lo, hi = np.percentile(a, (1, 99))
    a *= 255 / max(hi - lo, 1.0)
    g = np.hypot(ndi.sobel(a, 0), ndi.sobel(a, 1)) / 4
    edges = g[g > EDGE_MIN]
    return float(np.percentile(edges, 95)) if edges.size >= EDGE_COUNT else None


def _angle(half: Image.Image, axis: int) -> float:
    """Поворот, при котором линии вдоль оси собираются в самые острые пики."""

    def sharp(a: float) -> float:
        m = np.asarray(half.rotate(a, Image.Resampling.BILINEAR, fillcolor=255)) < INK
        return float((m.sum(axis).astype(float) ** 2).sum())

    n = round(TILT_MAX_DEG / TILT_STEP_DEG)
    # при равенстве ближе к нулю: на пустой половине наклона нет
    return max((k * TILT_STEP_DEG for k in range(-n, n + 1)), key=lambda a: (sharp(a), -abs(a)))


def _tilt(img: Image.Image) -> float:
    """На сколько градусов расходятся параллельные линии у противоположных краёв снимка."""
    im = img.copy()
    im.thumbnail((TILT_PX, TILT_PX))
    w, h = im.size
    left, right = im.crop((0, 0, w // 2, h)), im.crop((w // 2, 0, w, h))
    top, bottom = im.crop((0, 0, w, h // 2)), im.crop((0, h // 2, w, h))
    return max(abs(_angle(left, 0) - _angle(right, 0)), abs(_angle(top, 1) - _angle(bottom, 1)))


def photo_issues(img: Image.Image) -> list[dict]:
    """Причины переснять план. Нерезкий или тёмный снимок на перекос не проверяем: линий на нём
    не видно, а одной причины клиенту достаточно."""
    img = img.convert("L")
    if max(img.size) < MIN_SIDE_PX:
        return [dict(SMALL)]
    if float(np.median(np.asarray(img))) < DARK_MEDIAN:
        return [dict(DARK)]
    sharp = _sharpness(img)
    if sharp is not None and sharp < SHARP_MIN:
        return [dict(BLURRY)]
    return [dict(TILTED)] if _tilt(img) >= TILT_DIFF_DEG else []
