"""Вывод модели сегментации плана (R3, задача 4, D-076).

`seg_probs` считает вероятности классов (`render.CLASSES`: фон, стена, окно, дверь, арка) для
каждого пикселя растра тайлами 512 с перекрытием 64. На стыке тайлов веса плавно
спадают к краю: у края тайла сеть видит меньше контекста. Сессия onnxruntime одна на
процесс, два потока. Нет файла модели или он не открылся: `None` и одна строка в лог,
тогда распознавание идёт классикой.
"""

import logging
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image

from app.recognition.budget import check

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parent / "walls.onnx"
TILE = 512  # кратен 32: у сети 5 уровней
OVERLAP = 64
THREADS = 2


@cache
def _session(path: Path):
    try:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = THREADS
        opts.inter_op_num_threads = 1
        return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    except Exception:  # нет файла, битый файл, нет onnxruntime: работает классика
        log.warning("recognition model unavailable: %s", path)
        return None


def _weights(n: int) -> np.ndarray:
    """Вес по одной оси тайла: 1 в середине, линейно к ~0 на крайних OVERLAP пикселях."""
    w = np.ones(n, np.float32)
    ramp = (np.arange(OVERLAP, dtype=np.float32) + 0.5) / OVERLAP
    w[:OVERLAP] = ramp
    w[-OVERLAP:] = ramp[::-1]
    return w


def _starts(n: int) -> list[int]:
    step = TILE - OVERLAP
    return sorted({*range(0, n - TILE, step), n - TILE})


def seg_probs(img: Image.Image) -> np.ndarray | None:
    """Вероятности классов float32 [классы, H, W] той же формы, что картинка, или `None`."""
    sess = _session(MODEL_PATH)
    if sess is None:
        return None
    a = np.asarray(img.convert("L"), dtype=np.float32) / 255
    h, w = a.shape
    hh, ww = max(h, TILE), max(w, TILE)
    big = np.ones((hh, ww), np.float32)  # белое поле до размера тайла
    big[:h, :w] = a
    acc: np.ndarray | None = None  # число классов знает файл модели: 4, с круга 3 пять
    norm = np.zeros((hh, ww), np.float32)
    ys, xs = _starts(hh), _starts(ww)
    wy, wx = _weights(TILE), _weights(TILE)
    for y0 in ys:
        for x0 in xs:
            tile = big[None, None, y0 : y0 + TILE, x0 : x0 + TILE]
            (logits,) = sess.run(None, {"image": tile})
            if acc is None:
                acc = np.zeros((len(logits[0]), hh, ww), np.float32)
            z = logits[0] - logits[0].max(0, keepdims=True)
            p = np.exp(z)
            p /= p.sum(0, keepdims=True)
            # у края листа тайл не перекрывается соседом: вес там полный
            ky = wy.copy()
            kx = wx.copy()
            if y0 == ys[0]:
                ky[:OVERLAP] = 1
            if y0 == ys[-1]:
                ky[-OVERLAP:] = 1
            if x0 == xs[0]:
                kx[:OVERLAP] = 1
            if x0 == xs[-1]:
                kx[-OVERLAP:] = 1
            k = ky[:, None] * kx[None, :]
            acc[:, y0 : y0 + TILE, x0 : x0 + TILE] += p * k
            norm[y0 : y0 + TILE, x0 : x0 + TILE] += k
        check()
    assert acc is not None  # тайл всегда хотя бы один
    return acc[:, :h, :w] / norm[:h, :w]
