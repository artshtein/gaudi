"""Генерация проекта из заказа (docs/GENERATOR.md 3).

G0: титул и ведомость, G1: обмерный план, G2: зонирование и расстановка (шаги 1-5).
Шаги 6-11 появятся на этапах G3-G6; каждый добавляет данные в DesignModel и свои листы.
"""

import time
from dataclasses import dataclass
from typing import Any

import pymupdf

from app.domain.sheets import partitions_allowed, sheets_for
from app.generator import catalog, checks, electric, elevations, finish, furnish, plumbing, texts
from app.generator.context import Context, make_context
from app.generator.design import DesignModel, GeneratorInfo, LlmUsage, empty_design
from app.generator.drawing.sheet import SheetMeta, new_document, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.sheets import (
    axonometry,
    concept,
    elevation,
    engineering,
    furniture,
    furniture_dims,
    measure,
    sheet_list,
    site_checks,
    sockets_table,
    spec,
    surfaces,
    title,
    walls,
    zones,
)
from app.generator.sheets import electric as electric_sheets
from app.generator.sheets import estimate as estimate_sheet
from app.llm.client import LlmClient

RENDERED = {
    "1",
    "2",
    "3",
    "5",
    "6",
    "7",
    "8",
    "9-11",
    "12",
    "13",
    "14",
    "15",
    "16",
    "17",
    "18",
    "19",
    "20",
    "21",
    "22",
    "23-28",
    "29",
    "30",
    "31",
    "32",
    "33",
}  # какие листы из SPEC 14 генератор уже умеет


def field_rect() -> pymupdf.Rect:
    """Поле чертежа стандартного листа (для подбора масштаба до отрисовки)."""
    probe = new_document()
    _, lay = new_sheet(probe, SheetMeta(1, 1, "", None, "", "", ""))
    probe.close()
    return lay.field


@dataclass
class GenerationResult:
    design: DesignModel
    pdf: bytes
    report: dict[str, Any]


def sheet_plan(ctx: Context) -> list[dict[str, Any]]:
    return [
        {**s, "rendered": s["number"] in RENDERED}
        for s in sheets_for(ctx.profile, bool(ctx.design.partitions))
    ]


def _span(a: int, b: int) -> str:
    return str(a) if a == b else f"{a}-{b}"


def shown_plan(
    plan: list[dict[str, Any]], picked: list[str], rooms: dict[str, str], design: Any
) -> list[dict[str, Any]]:
    """Ведомость листа 2 по факту: какие коллажи собраны и сколько листов развёрток."""
    out = []
    for s in plan:
        s = dict(s)
        if s["number"] == "9-11" and s["rendered"]:
            if picked:
                s["number"] = _span(9, 8 + len(picked))
                s["title"] = "Коллажи помещений: " + ", ".join(rooms[r].lower() for r in picked)
            else:  # ни одного прямоугольного помещения: листов нет, коллажи делает дизайнер
                s["rendered"] = False
        if s["number"] == "23-28" and s["rendered"]:
            if design.elevations:
                s["number"] = _span(23, max(int(e.sheet) for e in design.elevations))
            else:  # развёрток нет: строка остаётся, листы не отрисованы
                s["rendered"] = False
        out.append(s)
    return out


def prepare(ctx: Context, llm: LlmClient) -> tuple[furnish.Furnished, list[str], list[str]]:
    """Расстановка, электрика, сантехника и отделка: всё, из чего потом строятся тексты.
    Общая часть generate и образца фикстуры site_texts (cases.texts_sample)."""
    furnished = furnish.run(ctx, llm)
    electric_notes = electric.run(ctx, furnished)
    ctx.design.plumbing = plumbing.place(ctx.model, furnished.plans, ctx.design, ctx.profile)
    finish_notes = finish.run(ctx, furnished.plans)
    return furnished, electric_notes, finish_notes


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
    furnished, electric_notes, finish_notes = prepare(ctx, llm)
    fr = field_rect()
    design.elevations, elevation_todo = elevations.run(
        ctx.model, furnished.plans, design, (fr.width / PT_PER_MM, fr.height / PT_PER_MM)
    )
    design.designer_todo += elevation_todo
    catalog.fill(design)
    texts.run(ctx, furnished.plans, furnished.why, llm)
    found = checks.hard(design, furnished.plans, ctx)
    hard = [v for v in found if not v.todo] + furnished.missing
    design.designer_todo += [v.text for v in found if v.todo]
    if partitions_allowed(ctx.profile) and not design.partitions:
        design.designer_todo.append(
            "клиент разрешил лёгкие перегородки, генератор их не ставит: решить, нужна ли, "
            "и тогда добавить лист 4"
        )
    plan = sheet_plan(ctx)
    pages = [s for s in plan if s["rendered"]]

    doc = new_document()
    concept_name = str(ctx.concept.get("name", ""))

    # «Лист 5 из 31»: номер как в ведомости, «из» по последнему номеру комплекта (D-036, D-049)
    total = max(int(str(s["number"]).split("-")[-1]) for s in plan)

    # штамп по индексу страницы, которую нарисует лист: подписи превью в админке. Лист без
    # страницы перезапишется следующим, вторая страница одного листа останется без подписи
    stamps: dict[int, str] = {}

    def meta(n: int, t: str, scale: int | None = None) -> SheetMeta:
        stamps[doc.page_count] = f"Лист {n}. {t}"
        return SheetMeta(n, total, t, scale, ctx.code, concept_name, ctx.date)

    title.render(doc, ctx, meta(1, title.TITLE))
    rooms = {r.id: r.name for r in zones.renamed(ctx).rooms}  # как на листе 5
    picked = concept.pick_rooms(furnished.plans, design)
    sheet_list.render(doc, ctx, meta(2, sheet_list.TITLE), shown_plan(plan, picked, rooms, design))
    scale = measure.scale_for(ctx, field_rect())
    soft = (
        furnished.soft
        + electric_notes
        + finish_notes
        + measure.render(doc, ctx, meta(3, measure.TITLE, scale))
    )
    soft += zones.render(doc, ctx, meta(5, zones.TITLE, scale))
    soft += furniture.render(doc, ctx, meta(6, furniture.TITLE, scale))
    soft += furniture_dims.render(doc, ctx, meta(7, furniture_dims.TITLE, scale))
    numbers = {s["number"] for s in pages}
    if "8" in numbers and (no_pictures := concept.render_mood(doc, ctx, meta(8, concept.MOOD))):
        design.designer_todo += no_pictures
    if "9-11" in numbers:
        for i, rid in enumerate(picked):
            title_i = f"{concept.COLLAGE}: {rooms[rid].lower()}"
            soft += concept.render_collage(doc, ctx, meta(9 + i, title_i), rid)
        if len(picked) < 3:
            missing = ", ".join(str(9 + i) for i in range(len(picked), 3))
            soft.append(f"Листы {missing}: не хватило прямоугольных помещений для коллажей")
            design.designer_todo.append(
                f"коллажи помещений: собрано {len(picked)} из 3, листы {missing} сделать вручную"
            )
        if no_photo := [
            rooms[r] for r in picked if concept.collage_image(ctx, furnished.plans[r]) is None
        ]:
            design.designer_todo.append(
                f"на коллажах ({', '.join(no_photo)}) рамки вместо фото, вставить референсы"
            )
    sheets = {**engineering.RENDER, **surfaces.RENDER, **electric_sheets.RENDER}
    for n, (sheet_title, render) in sheets.items():
        if n in numbers:
            soft += render(doc, ctx, meta(int(n), sheet_title, scale))
    if "20" in numbers:
        soft += sockets_table.render(doc, ctx, meta(20, sockets_table.TITLE))
    if "21" in numbers:
        soft += walls.render_walls(doc, ctx, meta(21, walls.WALLS, scale))
    if "22" in numbers:
        soft += walls.render_scheme(doc, ctx, meta(22, walls.SCHEME, scale))
    if "23-28" in numbers:
        for sheet_no in sorted({int(e.sheet) for e in design.elevations}):
            el_scale = design.elevations[0].scale
            soft += elevation.render(doc, ctx, meta(sheet_no, elevation.TITLE, el_scale))
    if "29" in numbers:
        soft += spec.render(doc, ctx, meta(29, spec.TITLE))
    if "30" in numbers:
        soft += walls.render_summary(doc, ctx, meta(30, walls.SUMMARY))
    if "31" in numbers:
        soft += site_checks.render(doc, ctx, meta(31, site_checks.TITLE))
    if "32" in numbers:
        soft += axonometry.render(doc, ctx, meta(32, axonometry.TITLE))
    if "33" in numbers:
        soft += estimate_sheet.render(doc, ctx, meta(33, estimate_sheet.TITLE))
        if no_price := estimate_sheet.build(ctx).unpriced(ctx.profile):
            design.designer_todo.append(f"смета: нет цены на {', '.join(no_price)}")
    doc.subset_fonts()
    page_count = doc.page_count
    pdf = doc.tobytes(garbage=3, deflate=True)
    doc.close()

    design.generator = GeneratorInfo(
        llm=LlmUsage(provider=llm.provider, calls=llm.calls, tokens=llm.used_tokens)
    )
    report = {
        "generator_version": design.generator.version,
        "pages": page_count,
        # если у какой-то страницы нет штампа, админка подпишет все «Страница N»
        "page_titles": [stamps[i] for i in range(page_count)]
        if all(i in stamps for i in range(page_count))
        else [],
        "sheets": [
            {"number": s["number"], "title": s["title"], "rendered": s["rendered"]} for s in plan
        ],
        "hard_violations": [
            {"code": v.code, "room_id": v.room_id, "text": v.text, "items": list(v.item_ids)}
            for v in hard
        ],
        "reviewed_rooms": furnished.reviewed,
        "layouts": furnished.layouts,
        "electric": {
            "sockets": len(design.electric.sockets),
            "switches": len(design.electric.switches),
            "lights": len(design.electric.lights),
            "groups": len(design.electric.groups),
        },
        "soft": soft,
        "designer_todo": design.designer_todo,
        "llm": design.generator.llm.model_dump(),
        "ms": int((time.monotonic() - t0) * 1000),
    }
    return GenerationResult(design=design, pdf=pdf, report=report)
