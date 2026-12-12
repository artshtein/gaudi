"""Обезличивание страницы чертежа (D-060): строки с персональными данными удаляются из PDF
(не просто закрашиваются), страница сохраняется как PNG или как одностраничный PDF без метаданных.

    uv run python scripts/anonymize_plan.py SRC.pdf --page 3 --out ../../docs/examples/x.png \\
        --blank 0.546,0.797,0.99,0.98

--blank закрывает область целиком: доли видимого листа x0,y0,x1,y1 от 0 до 1 (поворот страницы
учитывается). Штамп закрываем так всегда: в нём бывает текст кривыми, его по строкам не найти.
Текст удалённых строк скрипт не печатает, только их число.
После скрипта картинку обязательно смотрит человек.
"""

import argparse
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.recognition.anonymize import is_personal

PAD = 1.5  # пункты вокруг строки


def redact(page: pymupdf.Page, rects: list[pymupdf.Rect]) -> int:
    n = 0
    for b in page.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            text = "".join(s["text"] for s in line["spans"])
            if text.strip() and is_personal(text):
                x0, y0, x1, y1 = line["bbox"]
                r = pymupdf.Rect(x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD)
                page.add_redact_annot(r, fill=(1, 1, 1))
                n += 1
    for r in rects:
        page.add_redact_annot(r, fill=(1, 1, 1))
    # кривые убираем, только если область накрывает их целиком: рамка листа остаётся
    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
        graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
    )
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--page", type=int, required=True, help="номер страницы с 1")
    ap.add_argument("--out", required=True, help=".png или .pdf")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--blank", action="append", default=[], help="x0,y0,x1,y1 доли листа")
    a = ap.parse_args()

    src = pymupdf.open(a.src)
    doc = pymupdf.open()
    doc.insert_pdf(src, from_page=a.page - 1, to_page=a.page - 1)
    page = doc[0]
    w, h = page.rect.width, page.rect.height  # видимый лист, с поворотом
    rects = []
    for b in a.blank:
        x0, y0, x1, y1 = map(float, b.split(","))
        rects.append(pymupdf.Rect(x0 * w, y0 * h, x1 * w, y1 * h) * page.derotation_matrix)
    n = redact(page, rects)

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix == ".png":
        page.get_pixmap(dpi=a.dpi).save(out)
    else:
        doc.set_metadata({})
        doc.del_xml_metadata()
        doc.save(out, garbage=4, deflate=True, clean=True)
    print(f"страница {a.page}: удалено строк {n}, областей {len(rects)} → {out}")


if __name__ == "__main__":
    main()
