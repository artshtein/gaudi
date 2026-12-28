"""Оценка распознавания на тестовом наборе (SPEC 6.6, скилл gaudi-recognition).

    uv run python scripts/recog_eval.py            # таблица + строка в eval/history.jsonl
    uv run python scripts/recog_eval.py --check    # только сравнить с последней строкой (CI)
    uv run python scripts/recog_eval.py --check --jobs 5    # то же быстрее
    uv run python scripts/recog_eval.py --only vector-01 -v
    uv run python scripts/recog_eval.py --model -v     # растр маской модели R3, без записи

Набор: tests/recognition/dataset/<id>/{source.pdf, expected.json, meta.yaml}.
meta.yaml: subset (synthetic | vector), page (с 0), scale (знаменатель 1:N), note.
Подмножество raster (R2.0): только meta.yaml с from (исходный случай), dpi и variant;
картинка рендерится из source.pdf исходного случая (app/recognition/dataset.py), эталон
тот же, масштаб задан (1:N и dpi), scale_err меряет заглушку `guess_scale`.
Код выхода 1, если метрика любого подмножества или любого случая хуже последней строки
истории больше чем на 1 п.п. (IoU, точность, полнота ниже; ошибки площади и масштаба выше).
Строка с регрессом в историю не пишется. Новый случай набора или правка эталона меняют
средние: тогда `make recog-eval ARGS=--accept` записывает строку с пометкой accepted.
"""

import argparse
import json
import multiprocessing
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import yaml
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.domain.apartment.model import ApartmentModel
from app.recognition.dataset import render
from app.recognition.dataset import source as raster_source
from app.recognition.extract import extract
from app.recognition.metrics import (
    area_error,
    match_openings,
    match_rooms,
    scale_error,
    wall_iou,
    wall_iou_shift,
)
from app.recognition.ml.infer import seg_probs
from app.recognition.pipeline import Result, recognize_image, recognize_pdf
from app.recognition.raster import load, straighten, to_prims
from app.recognition.scale import MM_PER_PT_1, find_scale, guess_scale

EVAL_BUDGET_S = 120.0

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "tests" / "recognition" / "dataset"
HISTORY = ROOT / "eval" / "history.jsonl"
HIGHER = (
    "wall_iou",
    "door_p",
    "door_r",
    "window_p",
    "window_r",
    "arch_p",
    "arch_r",
    "room_p",
    "room_r",
)
LOWER = ("area_err", "scale_err")
TOL = 0.01


def _recognize(case: Path, meta: dict) -> tuple[ApartmentModel, Result, float, int]:
    """(эталон, результат, ошибка масштаба, мс) для векторного или растрового случая."""
    if meta["subset"] == "raster":
        src = raster_source(case)
        expected = ApartmentModel.model_validate_json((src / "expected.json").read_text())
        data, mm_per_px = render(case)
        t0 = time.perf_counter()
        # срок с запасом: раннер CI медленнее в 1,3-1,4 раза, raster-01 около 9 с из 15
        # (ревью ветки R2.0); время смотрим по колонке ms
        r = recognize_image(data, mm_per_px, budget_s=EVAL_BUDGET_S)
        ms = round((time.perf_counter() - t0) * 1000)
        img, k = load(data)
        guess = guess_scale(to_prims(straighten(img)[0]))
        return expected, r, scale_error(guess.mm_per_pt, mm_per_px * k), ms
    pdf = (case / "source.pdf").read_bytes()
    expected = ApartmentModel.model_validate_json((case / "expected.json").read_text())
    page = int(meta.get("page", 0))
    t0 = time.perf_counter()
    r = recognize_pdf(pdf, page)
    ms = round((time.perf_counter() - t0) * 1000)
    scale = find_scale(extract(pdf, page))
    true_scale = float(meta.get("scale", 0)) or 1
    return expected, r, scale_error(scale.mm_per_pt / MM_PER_PT_1, true_scale), ms


def evaluate(case: Path) -> dict:
    meta = yaml.safe_load((case / "meta.yaml").read_text())
    expected, r, scale_err, ms = _recognize(case, meta)
    got = r.model or ApartmentModel()
    dp, dr = match_openings(expected, got, ("door", "balcony_door"))
    wp, wr = match_openings(expected, got, ("window",))
    ap, ar = match_openings(expected, got, ("arch",))
    rp, rr = match_rooms(expected, got)
    return {
        "id": case.name,
        "subset": meta["subset"],
        "wall_iou": round(wall_iou(expected, got), 4),
        "wall_iou_shift": round(wall_iou_shift(expected, got), 4),
        "door_p": round(dp, 4),
        "door_r": round(dr, 4),
        "window_p": round(wp, 4),
        "window_r": round(wr, 4),
        "arch_p": round(ap, 4),
        "arch_r": round(ar, 4),
        "room_p": round(rp, 4),
        "room_r": round(rr, 4),
        "area_err": round(area_error(expected, got), 4) if got.rooms else 1.0,
        "scale_err": round(scale_err, 4),
        "confidence": r.confidence,
        "ms": ms,
        "issues": [i["code"] for i in r.issues],
    }


def summarize(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for subset in sorted({r["subset"] for r in rows}):
        part = [r for r in rows if r["subset"] == subset]
        out[subset] = {
            k: round(sum(r[k] for r in part) / len(part), 4)
            for k in (*HIGHER, *LOWER, "wall_iou_shift", "confidence", "ms")
        }
        out[subset]["n"] = len(part)
    return out


def regressions(now: dict[str, dict], last: dict[str, dict]) -> list[str]:
    """Метрики хуже прошлой строки больше чем на TOL; метрики, которых в ней нет, не сравниваются."""
    bad = [f"{name}: нет в текущем прогоне" for name in sorted(last.keys() - now.keys())]
    for name, m in now.items():
        prev = last.get(name)
        if not prev:
            continue
        for k in HIGHER:
            if k in prev and k in m and m[k] < prev[k] - TOL:
                bad.append(f"{name}.{k}: {prev[k]} → {m[k]}")
        for k in LOWER:
            if k in prev and k in m and m[k] > prev[k] + TOL:
                bad.append(f"{name}.{k}: {prev[k]} → {m[k]}")
    return bad


def _last() -> dict | None:
    if not HISTORY.exists():
        return None
    lines = [x for x in HISTORY.read_text().splitlines() if x.strip()]
    return json.loads(lines[-1]) if lines else None


def _commit() -> str:
    try:
        cmd = ["git", "describe", "--always", "--dirty"]
        return subprocess.check_output(cmd, text=True).strip()  # noqa: S603
    except Exception:
        return "?"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="не писать историю, только сравнить")
    ap.add_argument(
        "--accept",
        action="store_true",
        help="записать строку и при регрессе (осознанно: новый эталон или новый случай набора)",
    )
    ap.add_argument("--only", help="один случай набора")
    ap.add_argument("-v", action="store_true", help="подробно по случаям")
    ap.add_argument(
        "--model",
        action="store_true",
        help="маска стен растра от модели R3 при выключенной настройке; история не пишется",
    )
    ap.add_argument(
        "--jobs", type=int, default=1, help="случаев одновременно; колонка ms тогда завышена"
    )
    a = ap.parse_args()
    if a.model:
        os.environ["RECOGNITION_MODEL"] = "true"
        get_settings.cache_clear()
        if seg_probs(Image.new("L", (64, 64), 255)) is None:
            sys.exit("--model: walls.onnx не открылся, без него посчиталась бы классика")
    cases = sorted(p for p in DATASET.iterdir() if (p / "meta.yaml").exists())
    if a.only:
        cases = [c for c in cases if c.name == a.only]
    if a.jobs > 1:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(a.jobs, mp_context=ctx) as pool:
            rows = list(pool.map(evaluate, cases))
    else:
        rows = [evaluate(c) for c in cases]
    if a.v or a.only:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
    summary = summarize(rows)
    cols = ("n", *HIGHER, "wall_iou_shift", *LOWER, "confidence", "ms")
    print("subset    " + " ".join(f"{c:>9}" for c in cols))
    for subset, m in summary.items():
        print(f"{subset:<9} " + " ".join(f"{m[c]:>9}" for c in cols))
    if a.only:
        return
    per_case = {r["id"]: {k: r[k] for k in (*HIGHER, *LOWER)} for r in rows}
    last = _last()
    bad = ["Тестовый набор пуст"] if not rows else []
    if a.check and not last:
        bad.append("Нет эталонного прогона для сравнения")
    if last:
        # средние по подмножеству прячут регресс одного листа: сравниваем и по случаям
        bad += regressions(summary, last["subsets"]) + regressions(per_case, last.get("cases", {}))
    if bad:
        print("Регресс больше 1 п.п.:\n  " + "\n  ".join(bad))
    # строку с регрессом не пишем: иначе следующий --check сравнит с уже ухудшенной
    if not a.check and not a.model and (not bad or a.accept):
        HISTORY.parent.mkdir(exist_ok=True)
        line = {
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
            "commit": _commit(),
            "subsets": summary,
            "cases": per_case,
        }
        if bad:
            line["accepted"] = bad
        with HISTORY.open("a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        print("Строка записана в", HISTORY.relative_to(ROOT))
    sys.exit(1 if bad and not a.accept else 0)


if __name__ == "__main__":
    main()
