"""Диагностика R3 (D-076): IoU стен растра без зоны балкона, классика против модели.

    PYTHONPATH=. uv run python scripts/recog_balcony.py [walls.onnx]

Классика ограждение балкона vector-01 не находит, модель находит, и `wall_iou` сдвигает
весь план у того, кто разошёлся с эталоном (raster-01, 07..10). Здесь план совмещается по углу с эталоном без балкона и с
балконом, берётся лучшее, а всё выше фасада (y < 0) не считается. Правило одно для обоих
методов. Целей и базовой линии не меняет, в историю не пишет.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import recog_eval
from shapely.affinity import translate
from shapely.geometry import box

from app.core.config import get_settings
from app.domain.apartment.model import ApartmentModel
from app.recognition.metrics import _walls_shape, wall_iou
from app.recognition.ml import infer


def score(job: tuple[str, bool, str]) -> tuple[float, float]:
    """(официальный IoU, IoU без зоны балкона)."""
    case, model, onnx = job
    get_settings().recognition_model = model
    infer.MODEL_PATH = Path(onnx)
    if model and infer._session(infer.MODEL_PATH) is None:
        raise SystemExit(f"не открылся {onnx}")
    folder = recog_eval.DATASET / case
    expected, r, _, _ = recog_eval._recognize(folder, {"subset": "raster"})
    if r.model is None or not r.model.walls:
        return 0.0, 0.0
    official = wall_iou(expected, r.model)
    second = recog_eval.raster_source(folder) / "expected_no_balcony.json"
    if not second.exists():
        return official, official
    full = _walls_shape(expected)
    base = _walls_shape(ApartmentModel.model_validate_json(second.read_text()))
    got = _walls_shape(r.model)
    flat = box(-1e6, 0, 1e6, 1e6)
    best = 0.0
    for ref in (base, full):
        dx, dy = ref.bounds[0] - got.bounds[0], ref.bounds[1] - got.bounds[1]
        g, e = translate(got, dx, dy).intersection(flat), base.intersection(flat)
        best = max(best, e.intersection(g).area / e.union(g).area)
    return official, best


def main() -> None:
    onnx = sys.argv[1] if len(sys.argv) > 1 else str(infer.MODEL_PATH)
    cases = sorted(p.name for p in recog_eval.DATASET.glob("raster-*"))
    for name, model in (("классика", False), ("модель", True)):
        with ProcessPoolExecutor(6) as ex:
            rows = list(ex.map(score, [(c, model, onnx) for c in cases]))
        for k, title in enumerate(("wall_iou", "без балкона")):
            vals = [r[k] for r in rows]
            print(f"{name:9s}{title:12s}{sum(vals) / len(vals):.3f} ", *(f"{v:.2f}" for v in vals))


if __name__ == "__main__":
    main()
