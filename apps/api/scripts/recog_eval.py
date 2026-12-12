"""Оценка распознавания на тестовом наборе (SPEC 6.6, скилл gaudi-recognition).

    uv run python scripts/recog_eval.py            # таблица + строка в eval/history.jsonl
    uv run python scripts/recog_eval.py --check    # только сравнить с последней строкой (CI)
    uv run python scripts/recog_eval.py --only vector-01 -v

Набор: tests/recognition/dataset/<id>/{source.pdf, expected.json, meta.yaml}.
meta.yaml: subset (synthetic | vector), page (с 0), scale (знаменатель 1:N), note.
Код выхода 1, если метрика любого подмножества хуже последней строки истории больше чем
на 1 п.п. (IoU, точность, полнота ниже; ошибки площади и масштаба выше).
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.domain.apartment.model import ApartmentModel
from app.recognition.extract import extract
from app.recognition.metrics import area_error, match_openings, scale_error, wall_iou
from app.recognition.pipeline import recognize_pdf
from app.recognition.scale import MM_PER_PT_1, find_scale

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "tests" / "recognition" / "dataset"
HISTORY = ROOT / "eval" / "history.jsonl"
HIGHER = ("wall_iou", "door_p", "door_r", "window_p", "window_r")
LOWER = ("area_err", "scale_err")
TOL = 0.01


def evaluate(case: Path) -> dict:
    meta = yaml.safe_load((case / "meta.yaml").read_text())
    pdf = (case / "source.pdf").read_bytes()
    expected = ApartmentModel.model_validate_json((case / "expected.json").read_text())
    page = int(meta.get("page", 0))
    t0 = time.perf_counter()
    r = recognize_pdf(pdf, page)
    ms = round((time.perf_counter() - t0) * 1000)
    scale = find_scale(extract(pdf, page))
    true_scale = float(meta.get("scale", 0)) or 1
    got = r.model or ApartmentModel()
    dp, dr = match_openings(expected, got, ("door", "balcony_door"))
    wp, wr = match_openings(expected, got, ("window",))
    return {
        "id": case.name,
        "subset": meta["subset"],
        "wall_iou": round(wall_iou(expected, got), 4),
        "door_p": round(dp, 4),
        "door_r": round(dr, 4),
        "window_p": round(wp, 4),
        "window_r": round(wr, 4),
        "area_err": round(area_error(expected, got), 4) if got.rooms else 1.0,
        "scale_err": round(scale_error(scale.mm_per_pt / MM_PER_PT_1, true_scale), 4),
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
            for k in (*HIGHER, *LOWER, "confidence", "ms")
        }
        out[subset]["n"] = len(part)
    return out


def regressions(now: dict[str, dict], last: dict[str, dict]) -> list[str]:
    bad = []
    for subset, m in now.items():
        prev = last.get(subset)
        if not prev:
            continue
        for k in HIGHER:
            if m[k] < prev[k] - TOL:
                bad.append(f"{subset}.{k}: {prev[k]} → {m[k]}")
        for k in LOWER:
            if m[k] > prev[k] + TOL:
                bad.append(f"{subset}.{k}: {prev[k]} → {m[k]}")
    return bad


def _last() -> dict | None:
    if not HISTORY.exists():
        return None
    lines = [x for x in HISTORY.read_text().splitlines() if x.strip()]
    return json.loads(lines[-1]) if lines else None


def _commit() -> str:
    try:
        cmd = ["git", "rev-parse", "--short", "HEAD"]
        return subprocess.check_output(cmd, text=True).strip()  # noqa: S603
    except Exception:
        return "?"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="не писать историю, только сравнить")
    ap.add_argument("--only", help="один случай набора")
    ap.add_argument("-v", action="store_true", help="подробно по случаям")
    a = ap.parse_args()
    cases = sorted(p for p in DATASET.iterdir() if (p / "meta.yaml").exists())
    if a.only:
        cases = [c for c in cases if c.name == a.only]
    rows = [evaluate(c) for c in cases]
    if a.v or a.only:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
    summary = summarize(rows)
    cols = ("n", *HIGHER, *LOWER, "confidence", "ms")
    print("subset      " + " ".join(f"{c:>10}" for c in cols))
    for subset, m in summary.items():
        print(f"{subset:<11} " + " ".join(f"{m[c]:>10}" for c in cols))
    if a.only:
        return
    last = _last()
    bad = regressions(summary, last["subsets"]) if last else []
    if bad:
        print("Регресс больше 1 п.п.:\n  " + "\n  ".join(bad))
    if not a.check:
        HISTORY.parent.mkdir(exist_ok=True)
        line = {
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
            "commit": _commit(),
            "subsets": summary,
        }
        with HISTORY.open("a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
