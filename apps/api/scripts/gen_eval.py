"""Прогон генератора на 25 тестовых случаях (make gen-eval, docs/GENERATOR.md 1).

Пишет out/gen-eval/<случай>.pdf, PNG первого листа и report.md: время, листы, нарушения.
LLM по умолчанию выключена (LLM_PROVIDER из окружения не используется): --llm включает DeepSeek.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings
from app.generator.cases import build_case, case_ids
from app.generator.drawing.sheet import preview_png
from app.generator.pipeline import generate
from app.llm.client import LlmClient

OUT = Path(__file__).parents[3] / "out" / "gen-eval"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="звать DeepSeek (нужен ключ в .env)")
    ap.add_argument("--only", default="", help="подстрока в имени случая")
    a = ap.parse_args()
    s = get_settings().model_copy(update={"llm_provider": "deepseek" if a.llm else "none"})

    OUT.mkdir(parents=True, exist_ok=True)
    rows, failed = [], 0
    for template, family in case_ids():
        name = f"{template}__{family}"
        if a.only and a.only not in name:
            continue
        t0 = time.monotonic()
        try:
            r = generate(build_case(template, family), LlmClient(s), order_id=name)
        except Exception as e:
            failed += 1
            rows.append(f"| {name} | ошибка | | | | {type(e).__name__}: {e} |")
            print(f"✗ {name}: {e}")
            continue
        ms = int((time.monotonic() - t0) * 1000)
        (OUT / f"{name}.pdf").write_bytes(r.pdf)
        (OUT / f"{name}.png").write_bytes(preview_png(r.pdf, dpi=60)[0])
        found = r.report["hard_violations"]
        hard = [v for v in found if v["code"] != "NEED"]
        need = [v["text"] for v in found if v["code"] == "NEED"]
        failed += bool(hard)
        rows.append(
            f"| {name} | {r.report['pages']} | {ms} | {len(hard)} | {'; '.join(need)} | "
            f"{len(r.report['soft'])} замечаний, LLM {r.report['llm']['tokens']} ток. |"
        )
        mark = "✗" if hard else "✓"
        print(f"{mark} {name}: {r.report['pages']} л., {ms} мс, не поместилось {len(need)}")
        for v in hard:
            print(f"    {v['code']} {v['text']}")
    report = [
        "# gen-eval",
        "",
        f"Случаев {len(rows)}, с ошибками или нарушениями H1-H11 {failed}.",
        "Обязательное, что не поместилось (NEED), считается отдельно: решает дизайнер.",
        "",
        "| Случай | Листов | мс | Нарушений H | Не поместилось | Прочее |",
        "|---|---|---|---|---|---|",
        *rows,
        "",
    ]
    (OUT / "report.md").write_text("\n".join(report))
    print(f"→ {OUT}/report.md")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
