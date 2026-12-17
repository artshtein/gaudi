"""Растровые случаи набора R2.0 из векторных (план docs/plans/2026-12-17-recognition-r2-0.md).
Рядом с распознаванием, а не в тестах: им пользуется и scripts/recog_eval.py.

PNG в репозитории нет: страница `source.pdf` исходного случая рендерится при прогоне,
детерминированно. Вариант `scan`: JPEG q70 и поворот на 0,5°, как кривой скан.
"""

import io
from pathlib import Path

import pymupdf
import yaml
from PIL import Image

DATASET = Path(__file__).resolve().parents[2] / "tests" / "recognition" / "dataset"
MM_PER_INCH = 25.4


def source(case: Path) -> Path:
    """Папка исходного случая: эталон и PDF берутся оттуда."""
    meta = yaml.safe_load((case / "meta.yaml").read_text())
    return DATASET / meta["from"]


def render(case: Path, dpi: int | None = None) -> tuple[bytes, float]:
    """PNG или JPEG растрового случая и мм на пиксель (1:N исходного случая и dpi).
    `dpi` вместо значения из meta: проверка, что большая картинка после уменьшения
    распознаётся так же."""
    meta = yaml.safe_load((case / "meta.yaml").read_text())
    src = DATASET / meta["from"]
    smeta = yaml.safe_load((src / "meta.yaml").read_text())
    dpi = dpi or int(meta.get("dpi", 150))
    doc = pymupdf.open("pdf", (src / "source.pdf").read_bytes())
    pix = doc[int(smeta.get("page", 0))].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    buf = io.BytesIO()
    if meta.get("variant", "clean") == "scan":
        img = img.rotate(0.5, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        img.save(buf, "JPEG", quality=70)
    else:
        img.save(buf, "PNG")
    return buf.getvalue(), MM_PER_INCH / dpi * float(smeta["scale"])
