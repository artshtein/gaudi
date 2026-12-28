"""Среднее весов нескольких чекпойнтов обучения (D-100): один файл модели, скорость прежняя.

Круг 3 дообучен с весов круга 2, поэтому веса складываются. Порядок классов общий, арке без
своего выхода достаются веса двери (`load_init`).

uv run --group train python scripts/average_seg.py out.onnx round2.pt:0.5 r3-ep12.pt:0.5
"""

import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_seg import CLASSES, UNet, export, load_init


def average(parts: list[tuple[dict[str, torch.Tensor], float]]) -> UNet:
    if abs(sum(w for _, w in parts) - 1) > 1e-6:
        raise ValueError("Сумма долей должна быть 1")
    total: dict[str, torch.Tensor] = {}
    model = UNet(classes=len(CLASSES))
    for weights, share in parts:
        load_init(model, weights)
        for name, v in model.state_dict().items():
            total[name] = total.get(name, 0) + v.double() * share
    kinds = {name: v.dtype for name, v in model.state_dict().items()}
    model.load_state_dict({name: v.to(kinds[name]) for name, v in total.items()})
    return model


def main() -> None:
    out, *parts = sys.argv[1:]
    loaded = []
    for part in parts:
        path, share = part.rsplit(":", 1)
        loaded.append((torch.load(path, map_location="cpu")["model"], float(share)))
    export(average(loaded), Path(out))


if __name__ == "__main__":
    main()
