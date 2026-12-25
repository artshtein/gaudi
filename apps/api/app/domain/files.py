"""Определение типа файла по сигнатуре (не по расширению) и подготовка подложки."""

import io

import pi_heif
import pymupdf as fitz
from PIL import Image, ImageOps

pi_heif.register_heif_opener()  # фото с айфона (HEIC) открываются как обычные картинки

ALLOWED = {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/heic"}
THUMB_PX = 480
UNDERLAY_PX = 2400
PHOTOS = {"image/png", "image/jpeg", "image/webp", "image/heic"}  # референсы клиента
PHOTO_PX = 2000
# HEIC читается в память целиком. Полный кадр айфона это 8064×6048 (48,8 Мп), у Samsung 49,9 Мп:
# предел 40 Мп отказал бы обычным снимкам
HEIC_MAX_PIXELS = 50_000_000
HEIC_BRANDS = (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1", b"heif")
PHOTO_MAX_PIXELS = 120_000_000  # снимок 108 Мп проходит, картинка-бомба нет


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


def without_metadata(data: bytes) -> tuple[bytes, str]:
    """Полноразмерная копия фото плана и её тип: повёрнута по EXIF, самого EXIF нет, потому что
    геометка на фото плана это адрес клиента. PNG остаётся PNG, остальное становится JPEG."""
    src = Image.open(io.BytesIO(data))
    img = _on_white(ImageOps.exif_transpose(src))
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    buf = io.BytesIO()
    if src.format == "PNG":
        clean.save(buf, format="PNG")
        return buf.getvalue(), "image/png"
    clean.save(buf, format="JPEG", quality=92)
    return buf.getvalue(), "image/jpeg"


def image_to_png(data: bytes, max_px: int) -> bytes:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    img = _on_white(img)
    img.thumbnail((max_px, max_px))
    return _png(img)


def photo_to_jpeg(data: bytes) -> bytes:
    """Картинка клиента без метаданных: поворот из EXIF применяется к пикселям, а сам EXIF
    с геометкой, XMP и комментарии не переносятся. Пиксели копируются в новое изображение,
    потому что Pillow часть метаданных сохраняет сам."""
    src = Image.open(io.BytesIO(data))
    if src.width * src.height > PHOTO_MAX_PIXELS:
        raise ValueError("слишком большая картинка")
    src.draft("RGB", (PHOTO_PX, PHOTO_PX))  # JPEG сразу читается уменьшенным, память цела
    img = _on_white(ImageOps.exif_transpose(src))
    img.thumbnail((PHOTO_PX, PHOTO_PX))
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    buf = io.BytesIO()
    clean.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()
