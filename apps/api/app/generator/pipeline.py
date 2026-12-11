"""Генерация проекта из заказа (docs/GENERATOR.md 3). G0: титул и ведомость чертежей.

Шаги 1-11 пайплайна появятся на этапах G1-G6; каждый добавляет данные в DesignModel и свои листы.
"""

import time
from dataclasses import dataclass
from typing import Any

from app.domain.sheets import sheets_for
from app.generator.context import Context, make_context
from app.generator.design import DesignModel, GeneratorInfo, LlmUsage, empty_design
from app.generator.drawing.sheet import SheetMeta, new_document
from app.generator.sheets import sheet_list, title
from app.llm.client import LlmClient

RENDERED = {"1", "2"}  # какие листы из SPEC 14 генератор уже умеет


@dataclass
class GenerationResult:
    design: DesignModel
    pdf: bytes
    report: dict[str, Any]


def sheet_plan(ctx: Context) -> list[dict[str, Any]]:
    return [{**s, "rendered": s["number"] in RENDERED} for s in sheets_for(ctx.profile)]


def generate(
    package: dict[str, Any], llm: LlmClient, order_id: str | None = None
) -> GenerationResult:
    t0 = time.monotonic()
    design = empty_design(
        order_id=order_id or str(package.get("project_id", "")),
        apartment_version=int(package["apartment"]["version"]),
        profile_version=int(package["brief_profile"]["version"]),
        concept_slug=str((package.get("concept") or {}).get("slug", "")),
    )
    ctx = make_context(package, design)
    plan = sheet_plan(ctx)
    pages = [s for s in plan if s["rendered"]]

    doc = new_document()
    concept_name = str(ctx.concept.get("name", ""))

    def meta(n: int, t: str) -> SheetMeta:
        return SheetMeta(n, len(pages), t, None, ctx.code, concept_name, ctx.date)

    title.render(doc, ctx, meta(1, title.TITLE))
    sheet_list.render(doc, ctx, meta(2, sheet_list.TITLE), plan)
    doc.subset_fonts()
    pdf = doc.tobytes(garbage=3, deflate=True)
    doc.close()

    design.generator = GeneratorInfo(
        llm=LlmUsage(provider=llm.provider, calls=llm.calls, tokens=llm.used_tokens)
    )
    report = {
        "generator_version": design.generator.version,
        "pages": len(pages),
        "sheets": [
            {"number": s["number"], "title": s["title"], "rendered": s["rendered"]} for s in plan
        ],
        "hard_violations": [],
        "soft": [],
        "designer_todo": design.designer_todo,
        "llm": design.generator.llm.model_dump(),
        "ms": int((time.monotonic() - t0) * 1000),
    }
    return GenerationResult(design=design, pdf=pdf, report=report)
