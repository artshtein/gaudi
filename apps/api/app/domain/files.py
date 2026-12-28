"""Определение типа файла по сигнатуре (не по расширению) и подготовка подложки."""

import io
import threading
from collections.abc import Callable
from functools import wraps

import pi_heif
import pymupdf as fitz
from PIL import Image, ImageOps

pi_heif.register_heif_opener()  # фото с айфона (HEIC) открываются как обычные картинки

ALLOWED = {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/heic"}
THUMB_PX = 480
UNDERLAY_PX = 2500  # как raster.MAX_PX: второе сжатие размывает тонкие стены (D-111)
PHOTOS = {"image/png", "image/jpeg", "image/webp", "image/heic"}  # референсы клиента
PHOTO_PX = 2000
# JPEG читается сразу уменьшенным, поэтому проходит и снимок 108 Мп. PNG и WEBP раскрываются в
# память целиком, 4 байта на точку: крошечный файл мог занять больше гигабайта
PHOTO_MAX_PIXELS = {"JPEG": 120_000_000}
PHOTO_MAX_PIXELS_DEFAULT = 40_000_000
_PHOTO_SLOTS = threading.Semaphore(2)  # столько картинок процесс раскрывает одновременно
# HEIC читается в память целиком. Полный кадр айфона это 8064×6048 (48,8 Мп), у Samsung 49,9 Мп:
# предел 40 Мп отказал бы обычным снимкам
HEIC_MAX_PIXELS = 50_000_000
HEIC_BRANDS = (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1", b"heif")
PLAN_MAX_PIXELS = 120_000_000  # скан A1 в 300 dpi это 70 Мп, снимок телефона до 108 Мп


def _in_turn[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
    """Не больше двух распакованных картинок на процесс. Функции с этой очередью друг друга
    не вызывают: место занимается один раз, иначе две загрузки ждали бы друг друга вечно."""

    @wraps(fn)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with _PHOTO_SLOTS:
            return fn(*args, **kwargs)

    return run


def _open_plan(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    if img.width * img.height > PLAN_MAX_PIXELS:
        raise ValueError("слишком большая картинка")
    return img


def sniff(data: bytes) -> str | None:
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in HEIC_BRANDS:
        return "image/heic"
    return None


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def pdf_page_count(data: bytes) -> int:
    with fitz.open(stream=data, filetype="pdf") as doc:
        return doc.page_count


def pdf_render(data: bytes, page: int, max_px: int) -> bytes:
    with fitz.open(stream=data, filetype="pdf") as doc:
        p = doc[page]
        zoom = max_px / max(p.rect.width, p.rect.height)
        return p.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("png")


def _on_white(img: Image.Image) -> Image.Image:
    """Прозрачный фон (экспорт из планировщиков) кладётся на белый: при convert("RGB")
    он становится чёрным, и распознавание видит лист сплошной заливкой."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, rgba).convert("RGB")
    return img.convert("RGB")


@_in_turn
def open_heic(data: bytes) -> bytes:
    """HEIC становится JPEG без метаданных, остальные файлы возвращаются как есть. Дальше картинка
    идёт обычным путём, а распакованный кадр в 48 Мп живёт в памяти один раз. Поворот применяет
    сам декодер. Размер проверяется по заголовку, до распаковки."""
    if sniff(data) != "image/heic":
        return data
    with Image.open(io.BytesIO(data)) as img:
        if img.width * img.height > HEIC_MAX_PIXELS:
            raise ValueError("слишком большой HEIC")
        rgb = img if img.mode == "RGB" else _on_white(img)
        rgb.info.clear()
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=95, exif=b"")
        return buf.getvalue()


@_in_turn
def without_metadata(data: bytes) -> tuple[bytes, str]:
    """Полноразмерная копия фото плана и её тип: повёрнута по EXIF, самого EXIF нет, потому что
    геометка на фото плана это адрес клиента. PNG остаётся PNG, остальное становится JPEG."""
    src = _open_plan(data)
    img = _on_white(ImageOps.exif_transpose(src))
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    buf = io.BytesIO()
    if src.format == "PNG":
        clean.save(buf, format="PNG")
        return buf.getvalue(), "image/png"
    clean.save(buf, format="JPEG", quality=92)
    return buf.getvalue(), "image/jpeg"


@_in_turn
def image_to_png(data: bytes, max_px: int) -> bytes:
    img = ImageOps.exif_transpose(_open_plan(data))
    img = _on_white(img)
    img.thumbnail((max_px, max_px))
    return _png(img)


@_in_turn
def photo_to_jpeg(data: bytes) -> bytes:
    """Картинка клиента без метаданных: поворот из EXIF применяется к пикселям, а сам EXIF
    с геометкой, XMP и комментарии не переносятся. Пиксели копируются в новое изображение,
    потому что Pillow часть метаданных сохраняет сам."""
    src = Image.open(io.BytesIO(data))
    limit = PHOTO_MAX_PIXELS.get(src.format or "", PHOTO_MAX_PIXELS_DEFAULT)
    if src.width * src.height > limit:
        raise ValueError("слишком большая картинка")
    src.draft("RGB", (PHOTO_PX, PHOTO_PX))  # JPEG сразу читается уменьшенным, память цела
    img = _on_white(ImageOps.exif_transpose(src))
    img.thumbnail((PHOTO_PX, PHOTO_PX))
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    buf = io.BytesIO()
    clean.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()
