"""Скрипт make recog-eval: сводка и регресс (план R1, задача 7)."""

import importlib.util
from pathlib import Path

import pytest
import yaml

from app.domain.apartment.model import ApartmentModel
from app.recognition.metrics import match_openings, wall_iou
from app.recognition.pipeline import recognize_pdf

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("recog_eval", ROOT / "scripts" / "recog_eval.py")
assert _spec and _spec.loader
recog_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(recog_eval)

ROW = {
    "wall_iou": 0.9,
    "wall_iou_shift": 0.9,
    "door_p": 1.0,
    "door_r": 1.0,
    "window_p": 1.0,
    "window_r": 1.0,
    "arch_p": 1.0,
    "arch_r": 1.0,
    "room_p": 1.0,
    "room_r": 1.0,
    "area_err": 0.02,
    "scale_err": 0.0,
    "confidence": 0.9,
    "ms": 10,
}


def test_summary_by_subset():
    rows = [{**ROW, "subset": "vector"}, {**ROW, "subset": "vector", "wall_iou": 0.7}]
    s = recog_eval.summarize(rows)
    assert s["vector"]["n"] == 2
    assert s["vector"]["wall_iou"] == 0.8


def test_regression_over_one_point():
    last = {"vector": dict(ROW)}
    assert recog_eval.regressions({"vector": {**ROW, "wall_iou": 0.895}}, last) == []
    assert recog_eval.regressions({"vector": {**ROW, "wall_iou": 0.88}}, last)
    assert recog_eval.regressions({"vector": {**ROW, "area_err": 0.04}}, last)
    assert recog_eval.regressions({"synthetic": dict(ROW)}, last) == [
        "vector: нет в текущем прогоне"
    ]


def test_new_metric_not_compared():
    """В старой строке истории новой метрики нет: сравнение её пропускает, а не падает."""
    old = {k: v for k, v in ROW.items() if k != "room_r"}
    assert recog_eval.regressions({"vector-01": {**ROW, "room_r": 0.1}}, {"vector-01": old}) == []


@pytest.mark.parametrize("case", ["synthetic-04", "vector-03"])
def test_dataset_case_exact(case):
    """Случаи набора, которые распознаются точно: страховка от регресса прямо в pytest."""
    d = recog_eval.DATASET / case
    expected = ApartmentModel.model_validate_json((d / "expected.json").read_text())
    page = int(yaml.safe_load((d / "meta.yaml").read_text()).get("page", 0))
    r = recognize_pdf((d / "source.pdf").read_bytes(), page)
    assert r.model is not None
    assert wall_iou(expected, r.model) >= 0.99
    assert match_openings(expected, r.model, ("door", "balcony_door")) == (1.0, 1.0)
    assert match_openings(expected, r.model, ("window",)) == (1.0, 1.0)


def test_raster_case_row():
    """Растровый случай (R2.0): строка с подмножеством raster, эталон исходного случая,
    масштаб задан; синтетика с залитыми стенами даёт IoU выше 0,8."""
    row = recog_eval.evaluate(recog_eval.DATASET / "raster-06")
    assert row["subset"] == "raster"
    assert row["wall_iou"] > 0.8
    assert row["scale_err"] < 0.5  # заглушка по толщине стен на синтетике близка
