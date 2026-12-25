"""Определение типа файла по сигнатуре (не по расширению) и подготовка подложки."""

import io

import pi_heif
import pymupdf as fitz
from PIL import Image, ImageOps

pi_heif.register_heif_opener()  # фото с айфона (HEIC) открываются как обычные картинки

PHOTOS = {"image/png", "image/jpeg", "image/webp", "image/heic"}  # референсы клиента
ALLOWED = {"application/pdf", *PHOTOS}  # план
HEIC_BRANDS = (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1", b"heif")
THUMB_PX = 480
UNDERLAY_PX = 2400
PHOTO_PX = 2000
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


def _bare(img: Image.Image) -> Image.Image:
    """Только пиксели: Pillow часть метаданных (EXIF, комментарии) сохраняет сам."""
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    return clean


def _jpeg(img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    _bare(img).save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def plan_photo(data: bytes, max_px: int) -> tuple[bytes, bytes]:
    """Подложка PNG и полноразмерный JPEG на замену исходнику: оба повёрнуты по EXIF и без
    метаданных. На фото плана с телефона геометка это адрес клиента."""
    img = _on_white(ImageOps.exif_transpose(Image.open(io.BytesIO(data))))
    full = _jpeg(img, 92)
    img.thumbnail((max_px, max_px))
    return _png(_bare(img)), full


def photo_to_jpeg(data: bytes) -> bytes:
    """Картинка клиента без метаданных: поворот из EXIF применяется к пикселям, а сам EXIF
    с геометкой, XMP и комментарии не переносятся."""
    src = Image.open(io.BytesIO(data))
    if src.width * src.height > PHOTO_MAX_PIXELS:
        raise ValueError("слишком большая картинка")
    src.draft("RGB", (PHOTO_PX, PHOTO_PX))  # JPEG сразу читается уменьшенным, память цела
    img = _on_white(ImageOps.exif_transpose(src))
    img.thumbnail((PHOTO_PX, PHOTO_PX))
    return _jpeg(img, 88)
