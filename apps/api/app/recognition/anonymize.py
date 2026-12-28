"""Обезличивание страницы чертежа перед тем, как она попадёт в репозиторий или в набор
распознавания (D-060).

Правило осторожное: лучше закрасить лишнюю строку, чем оставить фамилию. Штамп всегда
закрывается целиком (`blank`): роль и фамилия в нём стоят в разных ячейках, а текст бывает
в кривых. После обезличивания каждую страницу смотрит человек: текст кривыми по строкам
не найти. Известные ложные срабатывания: «С.У.» у санузла, «ЖК-телевизор».
"""

import re

import pymupdf

_SURNAME = r"[А-ЯЁ][А-ЯЁа-яё-]{2,}"
_INITIAL = r"[А-ЯЁ]\.\s?(?:[А-ЯЁ]\.?)?"
# Фамилия И.О. / Фамилия И. / ФАМИЛИЯ И.О. / И.О. Фамилия; латиница так же
_INITIALS = re.compile(
    rf"{_SURNAME}\s+{_INITIAL}(?![а-яё])|[А-ЯЁ]\.\s?[А-ЯЁ]\.\s?{_SURNAME}"
    r"|\b[A-Z][A-Za-z-]{2,}\s+[A-Z]\.\s?(?:[A-Z]\.?)?"
)
# отчество выдаёт полное имя без инициалов
_PATRONYMIC = re.compile(r"[А-ЯЁ][а-яё]+(?:ович|евич|ьич|овна|евна|ична|инична)\b")
# роли в штампе, после которых идёт имя
_ROLES = re.compile(
    r"\b(заказчик|клиент|дизайнер|архитектор|разраб|пров\.|утв\.|исполнитель|автор|гип\b"
    r"|н\.\s?контр)",
    re.I,
)
# адрес: сокращение улицы, города или посёлка с названием с заглавной; квартира с номером.
# «кв.м», «ш. 600», «д. 110» на чертеже это площади и размеры, не адрес.
_ADDRESS = re.compile(
    # без re.I: после сокращения нужна заглавная («обл. плиткой» это облицовка, не область)
    r"(?<![А-Яа-яЁё])(?i:ул|пр-т|просп|пр|ш|б-р|бул|наб|пер|г|пос|мкр|обл)\.\s?[А-ЯЁ]"
    r"|(?<![А-Яа-яЁё])(?i:улица|проспект|переулок|бульвар|шоссе|набережная|квартира)\s"
    r"|(?<![А-Яа-яЁё])(?i:кв)\.?\s?\d|(?<![А-Яа-яЁё])(?i:корп(?:ус|\.))\s?\d"
    r"|\b(?i:область|район|р-н)\b"
)
_PHONE = re.compile(
    r"(\+7|\b8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}|\b\d{3}-\d{2}-\d{2}\b"
)
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_LONG_NUMBER = re.compile(r"\d{7,}")  # номера договоров и заказов
_COMPLEX = re.compile(r"(?<![А-ЯЁа-яё])ЖК(?![А-ЯЁа-яё])")
# «Вид А.», «Узел Б.» на чертеже не фамилии
_DRAWING_WORDS = re.compile(
    r"^(?:вид|узел|тип|ось|разрез|фрагмент|сечение|деталь)\s+[А-ЯЁA-Z]\.?$", re.I
)
_PATTERNS = (_INITIALS, _PATRONYMIC, _ROLES, _ADDRESS, _PHONE, _EMAIL, _LONG_NUMBER, _COMPLEX)

PAD = 1.5  # пункты вокруг строки


def _cp1251(text: str) -> str | None:
    """Текст в cp1251 под латинским шрифтом PyMuPDF отдаёт как latin-1 (кракозябры
    «Çàêàç÷èê»). Перекодирует слова, в которых таких букв больше половины; None, если
    таких слов нет. По словам, а не по строке: короткое ФИО в длинной латинской строке."""
    changed = False
    out = []
    for w in text.split(" "):
        letters = [c for c in w if c.isalpha()]
        if letters and sum("\u00c0" <= c <= "\u00ff" for c in letters) * 2 > len(letters):
            w = w.encode("latin-1", "ignore").decode("cp1251", "ignore")
            changed = True
        out.append(w)
    return " ".join(out) if changed else None


def is_personal(text: str) -> bool:
    """Строка похожа на персональные данные: имя, адрес, телефон, почта, номер договора, ЖК.
    Кракозябры из cp1251 проверяются и в перекодированном виде."""
    for variant in (text, _cp1251(text)):
        if variant is None:
            continue
        t = " ".join(variant.split())
        if not _DRAWING_WORDS.match(t) and any(r.search(t) for r in _PATTERNS):
            return True
    return False


def anonymize_page(
    pdf: bytes, page: int, blanks: list[tuple[float, float, float, float]]
) -> tuple[pymupdf.Document, int]:
    """Одна страница (с 0) в новом документе без ПДн. `blanks`: области в долях видимого
    листа, закрываются целиком вместе с кривыми. Возвращает документ и число удалённых строк.

    Аннотации и поля форм не копируются, все слои включены (текст выключенного слоя
    иначе не найти), скрытый текст, метаданные и вложения вычищаются."""
    src = pymupdf.open("pdf", pdf)
    doc = pymupdf.open()
    doc.insert_pdf(src, from_page=page, to_page=page, annots=False, widgets=False)
    ocgs = doc.get_ocgs()
    if ocgs:
        doc.set_layer(-1, on=list(ocgs), off=[])
    p = doc[0]
    w, h = p.rect.width, p.rect.height  # видимый лист, с поворотом
    n = 0
    for b in p.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            text = "".join(s["text"] for s in line["spans"])
            if text.strip() and is_personal(text):
                x0, y0, x1, y1 = line["bbox"]
                p.add_redact_annot(pymupdf.Rect(x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD))
                n += 1
    for fx0, fy0, fx1, fy1 in blanks:
        r = pymupdf.Rect(fx0 * w, fy0 * h, fx1 * w, fy1 * h) * p.derotation_matrix
        p.add_redact_annot(r, fill=(1, 1, 1))
    # кривые убираем, только если область накрывает их целиком: рамка листа остаётся
    p.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
        graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
    )
    doc.scrub(
        attached_files=True,
        embedded_files=True,
        hidden_text=True,
        javascript=True,
        metadata=True,
        xml_metadata=True,
        thumbnails=True,
        reset_fields=True,
    )
    return doc, n
