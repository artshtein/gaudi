"""Пары «картинка | метка цветом» из обучающего генератора, чтобы глазами сверить стили.

    uv run python scripts/seg_preview.py 20 out/seg [--from 0]

Метка: стена красная, окно синее, дверь зелёная.
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

from app.recognition.ml.render import render_sample

PALETTE = np.array([[255, 255, 255], [220, 40, 40], [40, 120, 230], [40, 180, 60]], np.uint8)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("n", type=int)
    ap.add_argument("out", type=Path)
    ap.add_argument("--from", dest="start", type=int, default=0)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for seed in range(args.start, args.start + args.n):
        img, label = render_sample(seed)
        grey = np.stack([np.asarray(img)] * 3, -1)
        over = (grey * 0.55 + PALETTE[label] * 0.45).astype(np.uint8)
        Image.fromarray(np.concatenate([grey, over], 1)).save(args.out / f"{seed:05d}.png")
        print(seed, img.size)


if __name__ == "__main__":
    main()
