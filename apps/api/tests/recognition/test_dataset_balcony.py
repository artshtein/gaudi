"""vector-01 без балкона (D-078): в основном эталоне ограждение есть, распознавание PDF его не
находит, совмещение по углу съезжает и метрики листа падают почти до нуля. Поломку стен,
проёмов и помещений квартиры на этом листе ловит прежний эталон."""

from app.domain.apartment.model import ApartmentModel
from app.recognition.dataset import DATASET
from app.recognition.metrics import match_openings, match_rooms, wall_iou
from app.recognition.pipeline import recognize_pdf


def test_vector_01_without_balcony():
    case = DATASET / "vector-01"
    expected = ApartmentModel.model_validate_json((case / "expected_no_balcony.json").read_text())
    got = recognize_pdf((case / "source.pdf").read_bytes(), 0).model
    assert got is not None
    assert wall_iou(expected, got) >= 0.955  # сейчас 0,965, допуск как в recog_eval
    for kinds in (("door", "balcony_door"), ("window",), ("arch",)):
        assert match_openings(expected, got, kinds) == (1.0, 1.0)
    assert match_rooms(expected, got) == (1.0, 1.0)
