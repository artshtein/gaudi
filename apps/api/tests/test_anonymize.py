"""Поиск персональных данных в строках чертежа (D-060). Все строки выдуманные."""

import pymupdf
import pytest

from app.recognition.anonymize import anonymize_page, is_personal


@pytest.mark.parametrize(
    "text",
    [
        "Иванова А.Б.",
        "Петров А. Б.",
        "А.Б. Сидоров",
        "Заказчик: Кузнецова Анна",
        "г. Энск, Тестовый пр-т 1 корпус 2",
        "кв. 248",
        "ул. Примерная, д. 5",
        "+7 (900) 000-00-00",
        "8 900 000 00 00",
        "test@example.com",
        "Договор 12345678",
        "ЖК Тестовый",
        "Дизайнер: Смирнова",
        "ИВАНОВ И.И.",
        "Иванов И.",
        "Ivanov I.I.",
        "Иванов Иван Иванович",
        "Разраб.",
        "Пров.",
        "г. Энск",
        "улица Ленина, дом 5, квартира 12",
        "кв 12",
        "123-45-67",
    ],
)
def test_personal(text):
    assert is_personal(text)


@pytest.mark.parametrize(
    "text",
    [
        "Н= 2801мм",
        "Обмерный план",
        "Экспликация помещений",
        "Кухня-гостиная",
        "Площадь м2",
        "1:50",
        "Коммуникационный щит",
        "Все привязки даны к неоштукатуренным стенам и перегородкам.",
        "12,45",
        "2700",
        "Лист 3",
        "Розетка двойная h=300",
        "ГВС и ХВС",
        "Радиаторы отопления водяные",
        "S=12,5 кв.м",
        "Площадь 54,3 кв. м",
        "ш. 600",
        "д. 110",
        "г. 450",
        "Пер. 1200",
        "пр. 2",
        "обл. плиткой",
        "пер. над дверью",
        "Вид А.",
        "Узел Б.",
    ],
)
def test_not_personal(text):
    assert not is_personal(text)


NAME = "Ivanov I.I. +7 900 000-00-00"  # helv без кириллицы


def _pdf_with_hidden_personal_data() -> bytes:
    """Страница, где ФИО спрятано в выключенном слое, в поле формы и в аннотации."""
    doc = pymupdf.open()
    page = doc.new_page(width=842, height=595)
    page.insert_text((50, 100), "Plan 1:50", fontname="helv")
    hidden = doc.add_ocg("скрытый", on=False)
    page.insert_text((50, 200), NAME, fontname="helv", oc=hidden)
    w = pymupdf.Widget()
    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.field_name = "client"
    w.field_value = NAME
    w.rect = pymupdf.Rect(50, 300, 300, 330)
    page.add_widget(w)
    page.add_freetext_annot(pymupdf.Rect(50, 400, 300, 430), NAME)
    return doc.tobytes()


def test_hidden_layer_widget_annot_removed():
    doc, _ = anonymize_page(_pdf_with_hidden_personal_data(), 0, [(0.9, 0.9, 1, 1)])
    out = pymupdf.open("pdf", doc.tobytes(garbage=4, deflate=False, clean=True))
    page = out[0]
    assert "Ivanov" not in page.get_text()
    assert "Plan 1:50" in page.get_text()
    assert not list(page.annots()) and not list(page.widgets())
    raw = b"".join(out.xref_stream(x) or b"" for x in range(1, out.xref_length()))
    raw += b"".join(out.xref_object(x).encode() for x in range(1, out.xref_length()))
    assert b"900 000" not in raw and b"Ivanov" not in raw


def test_blank_closes_area_on_rotated_page():
    doc = pymupdf.open()
    page = doc.new_page(width=842, height=595)
    page.set_rotation(270)
    # метка в нижнем правом углу видимого листа
    r = (
        pymupdf.Rect(
            page.rect.width - 60, page.rect.height - 30, page.rect.width - 10, page.rect.height - 10
        )
        * page.derotation_matrix
    )
    page.insert_text(pymupdf.Point(r.x0 + 2, r.y1 - 2), "STAMP", fontname="helv", rotate=270)
    out, _ = anonymize_page(doc.tobytes(), 0, [(0.8, 0.8, 1, 1)])
    assert "STAMP" not in out[0].get_text()


def test_personal_in_cp1251_mojibake():
    """Текст листа в cp1251 под латинским шрифтом читается кракозябрами: ищем и в нём."""
    garbled = "Заказчик Иванов И.И.".encode("cp1251").decode("latin-1")
    assert is_personal(garbled)
    assert not is_personal("GSPublisherVersion 0.12.100.100")
    assert not is_personal("ÀÁ 600".encode("cp1251", "ignore").decode("latin-1"))
