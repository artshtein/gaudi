"""Маски стен модели R3 по растрам набора: время вывода и расхождение платформ (D-076).

    uv run python scripts/seg_masks.py --out /tmp/mac            # сохранить маски
    uv run python scripts/seg_masks.py --out /tmp/linux --diff /tmp/mac

Ядра onnxruntime на ARM и x86 расходятся в последних знаках, а R1 ломается от перемычек
в 1-2 px. `--diff` печатает по случаю число пикселей, где маска стен иначе, чем в
сохранённой папке (прогон на другой машине).
"""

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.recognition.dataset import render
from app.recognition.ml.infer import seg_probs
from app.recognition.raster import SEG_WALL_P, load, straighten

DATASET = Path(__file__).resolve().parents[1] / "tests" / "recognition" / "dataset"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--diff", type=Path, help="папка с масками другой машины")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    seg_probs(load(render(DATASET / "raster-01")[0])[0].crop((0, 0, 64, 64)))  # сессия
    total = 0
    for case in sorted(DATASET.glob("raster-*")):
        img = straighten(load(render(case)[0])[0])[0]
        t0 = time.perf_counter()
        p = seg_probs(img)
        ms = round((time.perf_counter() - t0) * 1000)
        if p is None:
            sys.exit("модели нет")
        m = p[1] > SEG_WALL_P
        np.save(a.out / f"{case.name}.npy", np.packbits(m))
        line = f"{case.name} {img.width}x{img.height} {ms} мс"
        other = a.diff / f"{case.name}.npy" if a.diff else None
        if other and other.exists():
            o = np.unpackbits(np.load(other))[: m.size].reshape(m.shape).astype(bool)
            n = int((o != m).sum())
            total += n
            line += f" расходится {n} px"
        print(line, flush=True)
    if a.diff:
        print("всего расходится", total, "px")


if __name__ == "__main__":
    main()
