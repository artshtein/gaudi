"""Файл модели сегментации (R3, задача 3): контракт входа и выхода."""

from pathlib import Path

import numpy as np
import pytest

from app.recognition.ml.render import CLASSES

MODEL = Path(__file__).resolve().parents[3] / "app" / "recognition" / "ml" / "walls.onnx"


@pytest.mark.skipif(not MODEL.exists(), reason="нет walls.onnx: модель ещё не обучена")
def test_model_contract():
    import onnxruntime as ort

    assert MODEL.stat().st_size <= 10 * 1024 * 1024
    sess = ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])
    (inp,) = sess.get_inputs()
    (out,) = sess.get_outputs()
    assert (inp.name, out.name) == ("image", "logits")
    for h, w in ((384, 384), (512, 768)):  # размеры кратны 32, любые
        (logits,) = sess.run(None, {"image": np.ones((1, 1, h, w), np.float32)})
        assert logits.shape == (1, len(CLASSES), h, w) and logits.dtype == np.float32
