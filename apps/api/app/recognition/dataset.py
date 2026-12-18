"""Растровые случаи набора R2.0 из векторных (план docs/plans/2026-12-17-recognition-r2-0.md).
Рядом с распознаванием, а не в тестах: им пользуется и scripts/recog_eval.py.

PNG в репозитории нет: страница `source.pdf` исходного случая рендерится при прогоне,
детерминированно. Вариант `scan`: JPEG q70 и поворот на 0,5°, как кривой скан. `photo`:
фото листа с телефона (R2.1, задача 3): поворот на 1°, серая бумага (белое 228), свет
неровный (по углам на 12% темнее), шум σ 5 с постоянным зерном, JPEG q80. `crop`
(доли страницы x0, y0, x1, y1) вырезает чертёж: плотная картинка иначе уменьшится в
`raster.load` до 2500 px, и dpi вернётся к прежней.
"""

import io
from pathlib import Path

import numpy as np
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
    if crop := meta.get("crop"):
        x0, y0, x1, y1 = crop
        w, h = img.size
        img = img.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
    buf = io.BytesIO()
    variant = meta.get("variant", "clean")
    if variant == "scan":
        img = img.rotate(0.5, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        img.save(buf, "JPEG", quality=70)
    elif variant == "photo":
        _photo(img).save(buf, "JPEG", quality=80)
    else:
        img.save(buf, "PNG")
    return buf.getvalue(), MM_PER_INCH / dpi * float(smeta["scale"])


PHOTO_PAPER = 228  # яркость белой бумаги на фото
PHOTO_VIGNETTE = 0.12  # углы темнее центра
PHOTO_NOISE = 5.0  # σ шума матрицы


def _photo(img: Image.Image) -> Image.Image:
    img = img.rotate(1.0, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    a = np.asarray(img, dtype=np.float64)
    h, w = a.shape
    yy, xx = np.mgrid[0:h, 0:w]
    r2 = ((xx - w * 0.4) / w) ** 2 + ((yy - h * 0.45) / h) ** 2  # свет сбоку от центра
    light = 1.0 - PHOTO_VIGNETTE * r2 / r2.max()
    a = a * (PHOTO_PAPER / 255) * light
    a += np.random.default_rng(0).normal(0.0, PHOTO_NOISE, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).round().astype(np.uint8))
