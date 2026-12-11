"""Проверки раскладки: рамки подписей на листе и их пересечения."""

from math import cos, radians, sin

from shapely.geometry import Polygon

from app.generator.drawing.pdf import text_width_pt
from app.generator.drawing.primitives import Text
from app.generator.drawing.style import PT_PER_MM


def text_box(t: Text, scale: int) -> Polygon:
    """Рамка подписи в мм модели (с учётом поворота и якоря)."""
    size_pt = t.size_mm * PT_PER_MM
    w = text_width_pt(t.text, size_pt, t.bold) / PT_PER_MM * scale  # мм модели
    h = t.size_mm * 0.75 * scale
    a = radians(t.angle)
    ux, uy = cos(a), -sin(a)
    upx, upy = uy, -ux  # «вверх» для строки на листе с осью Y вниз
    shift = {"start": 0.0, "middle": -w / 2, "end": -w}[t.anchor]
    x0, y0 = t.at[0] + ux * shift, t.at[1] + uy * shift
    return Polygon(
        [
            (x0, y0),
            (x0 + ux * w, y0 + uy * w),
            (x0 + ux * w + upx * h, y0 + uy * w + upy * h),
            (x0 + upx * h, y0 + upy * h),
        ]
    )


def overlaps(texts: list[Text], scale: int, tolerance_mm2: float = 0.3) -> list[tuple[Text, Text]]:
    """Пары подписей, которые налезают друг на друга больше чем на tolerance (мм² на листе)."""
    boxes = [text_box(t, scale) for t in texts]
    lim = tolerance_mm2 * scale * scale
    out = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes[i].intersects(boxes[j]) and boxes[i].intersection(boxes[j]).area > lim:
                out.append((texts[i], texts[j]))
    return out
