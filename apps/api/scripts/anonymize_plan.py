"""Обезличивание страницы чертежа (D-060): строки с персональными данными удаляются из PDF
(не просто закрашиваются), штамп закрывается целиком, страница сохраняется как PNG или как
одностраничный PDF без метаданных, аннотаций, полей форм и скрытого текста.

    uv run python scripts/anonymize_plan.py SRC.pdf --page 3 --out ../../docs/examples/x.png \\
        --blank 0.546,0.797,0.99,0.98

--blank обязателен для штампа: доли видимого листа x0,y0,x1,y1 от 0 до 1 (поворот страницы
учитывается). В штампе роль и фамилия в разных ячейках, а текст бывает кривыми.
Текст удалённых строк скрипт не печатает, только их число.
После скрипта страницу обязательно смотрит человек.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.recognition.anonymize import anonymize_page


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--page", type=int, required=True, help="номер страницы с 1")
    ap.add_argument("--out", required=True, help=".png или .pdf")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--blank", action="append", default=[], help="x0,y0,x1,y1 доли листа")
    a = ap.parse_args()
    if not a.blank:
        ap.error("нужен --blank на штамп")

    blanks = []
    for b in a.blank:
        x0, y0, x1, y1 = map(float, b.split(","))
        blanks.append((x0, y0, x1, y1))
    doc, n = anonymize_page(Path(a.src).read_bytes(), a.page - 1, blanks)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix == ".png":
        doc[0].get_pixmap(dpi=a.dpi).save(out)
    else:
        doc.save(out, garbage=4, deflate=True, clean=True)
    print(f"страница {a.page}: удалено строк {n}, областей {len(blanks)} → {out}")


if __name__ == "__main__":
    main()
