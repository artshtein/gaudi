"""Пачка обучающих листов одним tar: рисуем на своей машине, учим в Colab (R3, задача 5).

    PYTHONPATH=. uv run python scripts/seg_pack.py 7000 /tmp/sheets.tar --seed 1

У Colab два медленных ядра, листы там рисуются часами. Лист хранится как WebP (картинка)
и PNG (метка). Шум и JPEG в пачку не входят: сжимаются плохо, их добавляет
`train_seg.CachedTiles` на каждый тайл заново.
"""

import argparse
import hashlib
import io
import multiprocessing as mp
import os
import tarfile
from dataclasses import replace
from pathlib import Path

import numpy as np
from PIL import Image

from app.recognition.ml.render import random_style, render
from app.recognition.ml.synthplan import random_plan

TRAIN_BASE = 2_000_000  # как в train_seg


def sheet(seed: int) -> tuple[int, bytes, bytes]:
    rng = np.random.default_rng((seed, 1))
    st = replace(random_style(rng), noise=0.0, jpeg=0)
    img, label = render(random_plan(seed), st, rng)
    a, b = io.BytesIO(), io.BytesIO()
    img.save(a, "WEBP", quality=82, method=2)
    Image.fromarray(label).save(b, "PNG")
    return seed, a.getvalue(), b.getvalue()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("n", type=int)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    base = TRAIN_BASE + args.seed * 100_000_000
    with tarfile.open(args.out, "w") as tar, mp.Pool(args.jobs) as pool:
        ml = Path(__file__).resolve().parents[1] / "app" / "recognition" / "ml"
        code = b"".join((ml / f).read_bytes() for f in ("render.py", "synthplan.py"))
        mark = hashlib.sha256(code).hexdigest()[:16].encode()  # как train_seg.sheets_version
        info = tarfile.TarInfo("VERSION")
        info.size = len(mark)
        tar.addfile(info, io.BytesIO(mark))
        for seed, img, label in pool.imap_unordered(sheet, range(base, base + args.n), 8):
            for name, data in ((f"{seed}.webp", img), (f"{seed}.png", label)):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    print(args.out, args.out.stat().st_size // 1_000_000, "МБ")


if __name__ == "__main__":
    main()
