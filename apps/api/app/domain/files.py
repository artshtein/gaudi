"""Определение типа файла по сигнатуре (не по расширению) и подготовка подложки."""

import io

import pymupdf as fitz
from PIL import Image, ImageOps

ALLOWED = {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/heic"}
THUMB_PX = 480
UNDERLAY_PX = 2400


def sniff(data: bytes) -> str | None:
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"heif"):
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


def image_to_png(data: bytes, max_px: int) -> bytes:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    img = _on_white(img)
    img.thumbnail((max_px, max_px))
    return _png(img)
