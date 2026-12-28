"""Типы помещений из таблицы экспликации (D-103)."""

from pathlib import Path

from app.domain.apartment.model import ApartmentModel, Point, Room
from app.recognition.explication import Row, name_rooms, table_rows
from app.recognition.extract import extract
from app.recognition.pipeline import recognize_pdf
from app.recognition.types import Prims, Text

DATASET = Path(__file__).parent / "dataset"


SQUARE = [Point(x=0, y=0), Point(x=1000, y=0), Point(x=1000, y=1000), Point(x=0, y=1000)]


def _pdf(name: str) -> bytes:
    return (DATASET / name / "source.pdf").read_bytes()


def _model(*rooms: tuple[str, float]) -> ApartmentModel:
    m = ApartmentModel.model_validate({"walls": [], "openings": [], "rooms": [], "fixed": []})
    m.rooms = [
        Room(id=f"r{i}", number=f"{i:02d}", name="Помещение", type=t, polygon=SQUARE, area_m2=a)
        for i, (t, a) in enumerate(rooms, 1)
    ]
    return m


def _types(m: ApartmentModel) -> list[str]:
    return [r.type for r in m.rooms]


def test_rows_of_real_table() -> None:
    rows = table_rows(extract(_pdf("vector-04"), 0))
    assert [(r.type, r.area) for r in rows] == [
        ("hallway", 7.8), ("bedroom", 13.68), ("kids", 13.68), ("kitchen_living", 15.13),
        ("bathroom", 3.3), ("storage", 2.07), ("balcony", 3.45),
    ]  # fmt: skip


def test_total_row_and_plan_captions_are_not_rows() -> None:
    def t(text: str, x: float, y: float) -> Text:
        return Text(text, (x, y, x + 40, y + 10), 0)

    rows = table_rows(
        Prims(texts=[t("Площадь", 100, 0), t("Кухня", 0, 20), t("9,5", 100, 20),
                     t("Санузел", 0, 40), t("4", 100, 40), t("Общая площадь", 0, 60),
                     t("13,5", 100, 60), t("Спальня", 300, 20), t("12,0", 400, 20)])
    )  # fmt: skip
    assert [(r.type, r.area) for r in rows] == [("kitchen", 9.5), ("bathroom_combined", 4.0)]
    assert table_rows(Prims(texts=[t("Кухня", 0, 20), t("9,5", 100, 20)])) == []


def test_real_plan_gets_types() -> None:
    res = recognize_pdf(_pdf("vector-04"), 0)
    assert res.model is not None
    got = sorted(r.type for r in res.model.rooms)
    # прихожая слилась со спальней из-за разрыва стены: такую площадь в таблице не ищем
    assert got.count("other") == 1
    assert {"kitchen_living", "bathroom", "storage", "balcony"} <= set(got)
    assert "rooms_from_table" in [i["code"] for i in res.issues]


def test_caption_on_plan_wins_and_takes_its_row() -> None:
    m = _model(("bedroom", 12.0), ("other", 12.1))
    assert name_rooms(m, [Row("Спальня", "bedroom", 12.0), Row("Детская", "kids", 12.0)])
    assert _types(m) == ["bedroom", "kids"]


def test_wet_and_dry_of_same_size_are_left_to_client() -> None:
    m = _model(("other", 3.3), ("other", 3.4))
    rows = [Row("Ванная", "bathroom", 3.3), Row("Кладовая", "storage", 3.4)]
    assert not name_rooms(m, rows)
    assert _types(m) == ["other", "other"]


def test_foreign_area_is_not_named() -> None:
    m = _model(("other", 21.6))
    assert not name_rooms(m, [Row("Спальня", "bedroom", 13.7), Row("Прихожая", "hallway", 7.8)])
