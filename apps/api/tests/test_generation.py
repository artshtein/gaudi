import uuid

import pymupdf
import pytest
from sqlalchemy import select

from app.core import storage
from app.core.config import Settings
from app.db.base import session_scope
from app.db.models import Design, GenerationJob
from app.generator.cases import build_case, case_ids
from app.generator.pipeline import generate
from app.llm.client import LlmClient
from app.services import generation
from tests.conftest import API, register
from tests.test_order_admin import staff, to_concept_selected

NO_LLM = Settings(llm_provider="none")


@pytest.mark.parametrize(("template", "family"), case_ids())
def test_generate_all_cases(template: str, family: str) -> None:
    pkg = build_case(template, family)
    r = generate(pkg, LlmClient(NO_LLM), order_id="0f0e0d0c-0000-4000-8000-000000000000")
    doc = pymupdf.open("pdf", r.pdf)
    assert doc.page_count == r.report["pages"] >= 20
    text = doc[0].get_text()
    assert "Дизайн-проект" in text and "Лист 1 из " in text and "0F0E0D0C" in text
    assert pkg["concept"]["name"] in text
    hard = [v for v in r.report["hard_violations"] if v["code"] != "NEED"]
    assert hard == [], hard  # H1-H11; NEED: обязательное не поместилось
    el = r.report["electric"]
    assert el["sockets"] > 10 and el["switches"] > 3 and el["lights"] > 5 and el["groups"] > 3
    assert r.design.order_id.startswith("0f0e0d0c")
    sheets = {s["number"]: s["rendered"] for s in r.report["sheets"]}
    assert all(sheets.values()), sheets  # G6: собран весь комплект (лист 4 только с перегородками)
    assert not [
        n
        for n in r.report["soft"]
        if n.startswith(("Лист 3", "Лист 5", "Лист 6", "Лист 1", "Лист 20"))
    ]
    assert r.design.furniture, "мебель расставлена"
    assert r.report["ms"] < 40_000
    plan = doc[2].get_text()
    assert "Обмерный план" in plan and "Экспликация помещений" in plan and "1:50" in plan
    model = pkg["apartment"]["model"]
    for room in model["rooms"]:
        assert room["name"] in plan


def test_no_client_pii_in_pdf() -> None:
    pkg = build_case("demo-2k-54", "family_2kids_cat")
    r = generate(pkg, LlmClient(NO_LLM))
    text = "".join(p.get_text() for p in pymupdf.open("pdf", r.pdf))
    assert pkg["client"]["user_id"] not in text.replace("case-", "")
    assert "@" not in text


def _ordered(client, make_client) -> tuple[str, object]:
    register(client)
    pid, slug = to_concept_selected(client)
    client.post(f"{API}/projects/{pid}/concepts/select", json={"slug": slug})
    assert client.post(f"{API}/projects/{pid}/order").status_code == 200
    op = staff(make_client)
    oid = op.get(f"{API}/admin/orders").json()[0]["id"]
    return oid, op


def _jobs(oid: str) -> list[GenerationJob]:
    with session_scope() as db:
        return list(
            db.scalars(
                select(GenerationJob)
                .where(GenerationJob.order_id == uuid.UUID(oid))
                .order_by(GenerationJob.created_at)
            )
        )


def test_order_queues_job_and_worker_builds_versions(client, make_client, s3) -> None:
    oid, op = _ordered(client, make_client)
    jobs = _jobs(oid)
    assert len(jobs) == 1 and jobs[0].status == "queued"

    d = op.get(f"{API}/admin/orders/{oid}/design").json()
    assert d["job"]["status"] == "queued" and d["design"] is None and d["versions"] == 0
    # пока задача в очереди, вторую не ставим
    assert op.post(f"{API}/admin/orders/{oid}/regenerate").status_code == 409

    generation.run(str(jobs[0].id))
    d = op.get(f"{API}/admin/orders/{oid}/design").json()
    assert d["job"]["status"] == "done" and d["design"]["version"] == 1
    assert d["design"]["pdf_url"] and d["design"]["report"]["pages"] >= 20
    pdf = storage.get_bytes(f"designs/{oid}/v1.pdf")
    assert pdf.startswith(b"%PDF")

    r = op.post(f"{API}/admin/orders/{oid}/regenerate")
    assert r.status_code == 200 and r.json()["job"]["status"] == "queued"
    generation.run(str(_jobs(oid)[-1].id))
    d = op.get(f"{API}/admin/orders/{oid}/design").json()
    assert d["design"]["version"] == 2 and d["versions"] == 2
    with session_scope() as db:
        assert len(db.scalars(select(Design)).all()) == 2


def test_storage_failure_marks_job_failed(client, make_client, monkeypatch) -> None:
    oid, op = _ordered(client, make_client)

    def boom(*a, **kw):
        raise RuntimeError("S3 недоступно")

    monkeypatch.setattr(storage, "put_bytes", boom)
    generation.run(str(_jobs(oid)[0].id))
    d = op.get(f"{API}/admin/orders/{oid}/design").json()
    assert d["job"]["status"] == "failed" and "S3 недоступно" in d["job"]["error"]
    assert d["design"] is None
    # после сбоя можно перезапустить
    assert op.post(f"{API}/admin/orders/{oid}/regenerate").status_code == 200


def test_inline_generation(client, make_client, s3, monkeypatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "generation_inline", True)
    oid, op = _ordered(client, make_client)
    d = op.get(f"{API}/admin/orders/{oid}/design").json()
    assert d["job"]["status"] == "done" and d["design"]["version"] == 1


def test_design_endpoints_staff_only(client, make_client) -> None:
    oid, op = _ordered(client, make_client)
    assert client.get(f"{API}/admin/orders/{oid}/design").status_code == 403
    assert client.post(f"{API}/admin/orders/{oid}/regenerate").status_code == 403
    missing = "00000000-0000-4000-8000-000000000000"
    assert op.get(f"{API}/admin/orders/{missing}/design").status_code == 404
    assert op.post(f"{API}/admin/orders/{missing}/regenerate").status_code == 404


def test_unknown_job_is_ignored() -> None:
    generation.run("00000000-0000-4000-8000-000000000000")  # не падает


def test_furniture_sheets_show_every_position() -> None:
    """Лист 6: у каждой позиции спецификации есть номер на плане; лист 5: легенда зон."""
    from app.generator.sheets.furniture import positions

    pkg = build_case("demo-2k-54", "family_2kids_cat")
    r = generate(pkg, LlmClient(NO_LLM))
    doc = pymupdf.open("pdf", r.pdf)
    titles = [doc[i].get_text() for i in range(doc.page_count)]
    zones_page, furn_page, dims_page = titles[3], titles[4], titles[5]  # листы 5, 6, 7
    assert "Зона сна" in zones_page and "детская" in zones_page
    assert "Лист 5 из" in zones_page and "Лист 6 из" in furn_page and "Лист 7 из" in dims_page
    from app.generator.context import make_context

    ctx = make_context(pkg, r.design)
    words = furn_page.split()
    for p in positions(ctx):
        assert words.count(str(p.num)) >= 2, p.name  # в таблице и на плане
    assert any(w.isdigit() and int(w) % 5 == 0 and int(w) > 20 for w in dims_page.split())


def test_electric_sheets() -> None:
    """Листы 17-20: светильники, выключатели, у каждой розетки высота, итог ведомости."""
    from app.generator.sheets.sockets_table import rows

    pkg = build_case("demo-2k-54", "family_2kids_cat")
    r = generate(pkg, LlmClient(NO_LLM))
    by = _pages_by_sheet(r.pdf)
    light, switches, sockets, table = (by[n] for n in (17, 18, 19, 20))
    assert "Лист 17 из" in light and "План освещения" in light and "точечный светильник" in light
    assert "Лист 18 из" in switches and "проходной выключатель" in switches
    assert "Лист 19 из" in sockets and "Лист 20 из" in table
    el = r.design.electric
    heights = [w for w in sockets.split() if w.startswith(("h", "2×h", "3×h"))]
    assert len(heights) >= len(el.sockets)
    from app.generator.context import make_context

    ctx = make_context(pkg, r.design)
    total = len(el.sockets) + len(el.switches)
    assert len(rows(ctx)) == total
    assert f"Всего блоков: {total}" in table


def test_engineering_and_surface_sheets() -> None:
    """Листы 12-16: подпись высоты у каждого вывода, итог полов, отметка у каждого помещения."""
    from app.generator.context import make_context
    from app.generator.plan.engineering import plumbing_label
    from app.generator.sheets.surfaces import floor_rows, level_text

    pkg = build_case("demo-2k-54", "family_2kids_cat")
    r = generate(pkg, LlmClient(NO_LLM))
    by = _pages_by_sheet(r.pdf)
    plumb, warm, floors, skirting, ceilings = (by[n] for n in (12, 13, 14, 15, 16))
    assert "Лист 12 из" in plumb and "Лист 16 из" in ceilings
    flat = " ".join(plumb.split())
    for p in r.design.plumbing:
        assert plumbing_label(p) in flat, plumbing_label(p)
    assert r.design.warm_floors and "ТП " in warm and "т/рег. h900" in warm
    ctx = make_context(pkg, r.design)
    _, total = floor_rows(ctx)
    assert abs(total - sum(f.area_m2 for f in r.design.floors)) < 0.011
    assert f"{total:.2f}".replace(".", ",") in floors
    assert "Итого" in skirting
    levels = [w for w in ceilings.split() if w.startswith("+")]
    assert len(levels) >= 2 * len(r.design.ceilings)  # на плане и в ведомости
    assert all(level_text(c.level_mm) in levels for c in r.design.ceilings)


def test_wall_finish_and_elevation_sheets() -> None:
    """Листы 21-30: ведомость отделки сходится с walls_finish, у розеток на развёртках высота,
    листы развёрток идут подряд с 23, сводная ведомость в конце."""
    import re

    from app.generator.context import make_context
    from app.generator.sheets.walls import wall_rows

    pkg = build_case("demo-2k-54", "family_2kids_cat")
    r = generate(pkg, LlmClient(NO_LLM))
    doc = pymupdf.open("pdf", r.pdf)
    pages = [doc[i].get_text() for i in range(doc.page_count)]
    numbers = [int(m.group(1)) for t in pages for m in [re.search(r"Лист (\d+) из", t)] if m]
    el_sheets = sorted({int(e.sheet) for e in r.design.elevations})
    tail = numbers[numbers.index(21) :]
    assert tail == [21, 22, *el_sheets, 29, 30, 31, 32, 33]
    assert el_sheets == list(range(23, 23 + len(el_sheets)))
    ctx = make_context(pkg, r.design)
    _, total = wall_rows(ctx)
    assert abs(total - sum(w.area_m2 for w in r.design.walls_finish)) < 0.011
    by = _pages_by_sheet(r.pdf)
    assert f"{total:.2f}".replace(".", ",") in by[21]
    elev_text = " ".join(by[n] for n in el_sheets)
    for e in r.design.elevations:
        assert f"{e.number}." in elev_text
    heights = [w for w in elev_text.split() if re.fullmatch(r"(\d×)?h\d+", w)]
    sockets_on_walls = sum(
        1
        for s in r.design.electric.sockets
        if any(e.wall_id == s.wall_id and e.room_id == s.room_id for e in r.design.elevations)
    )
    assert len(heights) >= sockets_on_walls
    assert "Сводная ведомость материалов" in by[30] and "Полы" in by[30]
    assert not [
        x for x in r.report["soft"] if re.match(r"Лист (2[1-8]|30)", x)
    ]  # подписи не налезают


def _pages_by_sheet(pdf: bytes) -> dict[int, str]:
    import re

    doc = pymupdf.open("pdf", pdf)
    out: dict[int, str] = {}
    for p in doc:
        t = p.get_text()
        if m := re.search(r"Лист (\d+) из", t):
            out[int(m.group(1))] = t
    return out


def test_moodboard_and_collages() -> None:
    """Листы 8-11 без фотографий: палитра с кодами NCS, материалы, рамки, три коллажа."""
    pkg = build_case("demo-2k-54", "family_2kids_cat")
    pkg["concept"] = {**pkg["concept"], "images": {}}
    r = generate(pkg, LlmClient(NO_LLM))
    pages = _pages_by_sheet(r.pdf)
    assert {8, 9, 10, 11} <= set(pages)
    for p in pkg["concept"]["palette"]:
        assert p["code"] in pages[8] and p["name"] in pages[8]
    assert pkg["concept"]["materials"]["floor"] in pages[8]
    assert "Место для фото-референса концепции" in pages[8]  # картинок в библиотеке нет
    assert any("картинки концепции нет" in t for t in r.design.designer_todo)
    assert any("на коллажах" in t and "рамки вместо фото" in t for t in r.design.designer_todo)
    collages = [pages[n] for n in (9, 10, 11)]
    assert all("Место для фото-референса помещения" in t for t in collages)
    assert "кухня" in collages[0].lower() and "санузел" in collages[2].lower()
    assert any(pkg["concept"]["materials"]["kitchen_fronts"] in t for t in collages)
    assert not [x for x in r.report["soft"] if x.startswith(("Лист 9", "Лист 10", "Лист 11"))]


def test_studio_still_gets_three_collages() -> None:
    """В студии нет спальни: третий коллаж добирается из других помещений."""
    r = generate(build_case("demo-studio-27", "single_studio"), LlmClient(NO_LLM))
    pages = _pages_by_sheet(r.pdf)
    assert {9, 10, 11} <= set(pages)
    heads = [pages[n].split("Коллаж помещения: ")[1].split("\n")[0] for n in (9, 10, 11)]
    assert len(set(heads)) == 3


def test_concept_image_inserted(tmp_path, monkeypatch) -> None:
    """Картинка концепции из apps/web/public встаёт вместо рамки; путь за папку не берётся."""
    from app.core.config import get_settings
    from app.generator.sheets import concept

    pkgs = tmp_path / "packages"
    public = tmp_path / "apps" / "web" / "public" / "concepts"
    pkgs.mkdir()
    public.mkdir(parents=True)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False)
    pix.save(str(public / "mb.png"))
    pix.save(str(tmp_path / "apps" / "web" / "secret.png"))
    monkeypatch.setattr(get_settings(), "packages_dir", str(pkgs))
    assert concept.image_path({"images": {"moodboard": "/concepts/mb.png"}}, "moodboard")
    assert concept.image_path({"images": {"moodboard": "/../secret.png"}}, "moodboard") is None
    assert concept.image_path({}, "moodboard") is None


def test_spec_sheet() -> None:
    """Лист 29: каждая позиция спецификации в таблице, у мебели три уровня."""
    from app.generator.context import make_context
    from app.generator.sheets.spec import table_rows

    pkg = build_case("demo-3k-68", "family_2kids_cat")
    r = generate(pkg, LlmClient(NO_LLM))
    page = "".join(_pages_by_sheet(r.pdf)[29].split())  # перенос строки в ячейке не мешает
    rows = table_rows(make_context(pkg, r.design))
    assert len(rows) >= 15
    for row in rows:
        assert "".join(row[1].split()) in page and "".join(row[5].split()) in page
    assert all(f.tiers.budget and f.tiers.premium for f in r.design.furniture)
    assert not [x for x in r.report["soft"] if x.startswith("Лист 29")]


def test_site_checks_sheet_and_full_set() -> None:
    """Лист 31 с пунктами и пояснениями; все листы комплекта кроме 4 без перегородок, «из 33»."""
    r = generate(build_case("demo-2k-54", "family_2kids_cat"), LlmClient(NO_LLM))
    by = _pages_by_sheet(r.pdf)
    page = "".join(by[31].split())
    for c in r.design.site_checks:
        assert "".join(c.split(": ", 1)[1].split())[:40] in page
    assert "Почемутак" in page
    expected = {1, 2, 3, *range(5, 23), 30, 29, 31, 32, 33}
    assert expected <= set(by) and 4 not in by
    assert all("из 33" in t for t in by.values())


def test_collages_fallback_and_todo() -> None:
    """Непрямоугольные помещения в коллаж не идут: добираем любыми прямоугольными, а если и их
    не хватило, дизайнеру задача и замечание по листам."""
    from dataclasses import replace

    from app.generator import analyze as an
    from app.generator.context import make_context
    from app.generator.pipeline import shown_plan
    from app.generator.sheets import concept

    pkg = build_case("demo-studio-27", "single_studio")
    r = generate(pkg, LlmClient(NO_LLM))
    plans = an.analyze(make_context(pkg, r.design).model)
    hall = next(k for k, p in plans.items() if p.room.type == "hallway")
    plans[hall] = replace(plans[hall], has_zone=False)
    picked = concept.pick_rooms(plans, r.design)
    assert hall not in picked and len(picked) == min(3, sum(p.has_zone for p in plans.values()))
    rooms = {k: p.room.name for k, p in plans.items()}
    plan = [
        {"number": "9-11", "title": "x", "scale": None, "stage": "base", "rendered": True},
        {"number": "23-28", "title": "y", "scale": None, "stage": "tech", "rendered": True},
    ]
    shown = shown_plan(plan, picked[:2], rooms, r.design)
    assert shown[0]["number"] == "9-10" and rooms[picked[0]].lower() in shown[0]["title"]
    last = max(int(e.sheet) for e in r.design.elevations)
    assert shown[1]["number"] == ("23" if last == 23 else f"23-{last}")
    # ни коллажей, ни развёрток: строки в ведомости есть, но листов нет
    empty = shown_plan(plan, [], rooms, r.design.model_copy(update={"elevations": []}))
    assert [s["rendered"] for s in empty] == [False, False]


def test_tile_step_and_colors() -> None:
    from app.generator.sheets import concept

    assert concept.tile_step("плитка белая 20×20", "tile") == (200, 200)
    assert concept.tile_step("керамогранит 60x120", "tile") == (600, 1200)
    assert concept.tile_step("микроцемент графит", "tile") is None
    assert concept.tile_step("плитка кабанчик белая", "backsplash") == (300, 75)
    assert concept.tile_step("кабанчик 7,5×30", "backsplash") == (300, 75)


def test_collage_shortage_reported_by_pipeline(monkeypatch) -> None:
    from app.generator.sheets import concept

    real = concept.pick_rooms
    monkeypatch.setattr(concept, "pick_rooms", lambda plans, design: real(plans, design)[:2])
    r = generate(build_case("demo-2k-54", "family_2kids_cat"), LlmClient(NO_LLM))
    assert 11 not in _pages_by_sheet(r.pdf)
    assert any(x.startswith("Листы 11: не хватило") for x in r.report["soft"])
    assert any("собрано 2 из 3" in t for t in r.design.designer_todo)


def test_backsplash_drawn_over_wall_paint() -> None:
    """Фартук на коллаже кухни в цвет своего материала, а не краски стены (зона main снизу)."""
    from collections import Counter

    from app.domain.concepts import with_collages
    from app.generator.cases import _concepts
    from app.generator.context import make_context
    from app.generator.sheets import concept

    pkg = build_case("demo-2k-54", "family_2kids_cat")
    pkg["concept"] = with_collages(next(c for c in _concepts() if c["slug"] == "minimal-graphite"))
    r = generate(pkg, LlmClient(NO_LLM))
    ctx = make_context(pkg, r.design)
    plans = concept.analyze(ctx.model)
    kid = next(k for k, p in plans.items() if p.room.type in ("kitchen", "kitchen_living"))
    v = concept.main_wall(ctx.model, plans[kid], ctx.design)
    z = next(z for z in v.zones if z.kind == "backsplash")
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=400)
    area = pymupdf.Rect(0, 0, 600, 400)
    right, _ = concept._draw_wall(page, ctx, v, area, "пол", False)
    k = right / v.length
    base = (area.height - (v.height + concept.FLOOR_H) * k) / 2 + v.height * k
    pix = page.get_pixmap(dpi=144)
    zoom = 2.0
    samples = Counter(
        "{:02x}{:02x}{:02x}".format(
            *pix.pixel(
                round((z.x0 + (z.x1 - z.x0) * fx) * k * zoom),
                round((base - (z.y0 + (z.y1 - z.y0) * fy) * k) * zoom),
            )
        )
        for fx in (0.13, 0.37, 0.61, 0.83)
        for fy in (0.21, 0.47, 0.73)
    )
    mat = next(w.material for w in ctx.design.walls_finish if w.code == z.label)
    assert (
        samples.most_common(1)[0][0]
        == concept.material_color(mat, ctx, "#000000").lstrip("#").lower()
    )


def test_axonometry_sheet() -> None:
    """Лист 32: два вида изометрией со стороны входа и с противоположной, подписи и
    примечание о срезе; за ним только смета, «из 33» на всех листах."""
    r = generate(build_case("demo-2k-54", "family_2kids_cat"), LlmClient(NO_LLM))
    by = _pages_by_sheet(r.pdf)
    assert max(by) == 33
    page = " ".join(by[32].split())
    assert "Аксонометрия квартиры" in page
    assert "Вид со стороны входа" in page and "Вид с противоположной стороны" in page
    assert "1,5 м" in page and "без масштаба" in page
    assert not [x for x in r.report["soft"] if x.startswith("Лист 32")]
    doc = pymupdf.open("pdf", r.pdf)
    p32 = next(p for p in doc if "Лист 32 из" in p.get_text())
    assert len(p32.get_drawings()) > 200  # грани видов, не пустой лист
    # отделка стен цветами ведомости (верх панели без тона), строка легенды
    assert "Отделка стен по ведомости листа 21" in page
    fills = {tuple(round(c * 255) for c in d["fill"]) for d in p32.get_drawings() if d.get("fill")}
    colors = {w.color.hex.lower() for w in r.design.walls_finish if w.color is not None}
    want = {tuple(int(h[k : k + 2], 16) for k in (1, 3, 5)) for h in colors}
    assert want and want & fills


def test_axonometry_sheet_empty_apartment() -> None:
    """Квартира без мебели и оборудования (и вовсе без стен) даёт лист без ошибок."""
    from app.domain.apartment.model import ApartmentModel
    from app.generator.context import make_context
    from app.generator.design import empty_design
    from app.generator.drawing.sheet import SheetMeta, new_document
    from app.generator.sheets import axonometry

    pkg = build_case("demo-studio-27", "single_studio")
    design = empty_design("o", 1, 1, "c")
    ctx = make_context(pkg, design)
    ctx.model.fixed = []
    for model in (ctx.model, ApartmentModel()):
        ctx.model = model
        doc = new_document()
        soft = axonometry.render(doc, ctx, SheetMeta(32, 32, axonometry.TITLE, None, "", "", ""))
        assert doc.page_count == 1
        if not model.walls:
            assert soft and soft[0].startswith("Лист 32")


def test_axonometry_corner_by_entrance_door() -> None:
    """Угол первого вида по входной двери (зритель снаружи у двери); без найденной двери
    подписи нейтральные по сторонам света, а не «со стороны входа» (ревью)."""
    from app.domain.apartment.model import ApartmentModel
    from app.generator.sheets import axonometry
    from app.scene.build import build_scene, entrance

    model = ApartmentModel.model_validate(
        build_case("demo-2k-54", "family_2kids_cat")["apartment"]["model"]
    )
    door = entrance(model)
    assert door is not None
    (cx, cy), (nx, ny), _ = door
    corner, captions = axonometry.views_for(model, build_scene(model, None))
    # дверь (5100, 6600) на южной стене, нормаль внутрь (0, −1): зритель с юга, дверь
    # восточнее центра габарита
    assert (round(cx), round(cy), round(nx), round(ny)) == (5100, 6600, 0, -1)
    assert corner == "se"
    assert captions == axonometry.CAPTIONS

    model.openings = [o for o in model.openings if o.type != "door"]
    assert entrance(model) is None
    corner, captions = axonometry.views_for(model, build_scene(model, None))
    assert corner == "se"
    assert captions == ("Вид с юго-востока", "Вид с северо-запада")


def test_allowed_partitions_do_not_promise_sheet_4() -> None:
    """Клиент разрешил перегородки, генератор их не ставит: листа 4 нет, дизайнер знает (D-091)."""
    pkg = build_case("demo-studio-27", "single_studio")
    pkg["brief_profile"]["effective"]["spaces"]["partitions_allowed"] = "yes"
    r = generate(pkg, LlmClient(NO_LLM))
    assert "4" not in [s["number"] for s in r.report["sheets"]]
    assert any("разрешил лёгкие перегородки" in t for t in r.report["designer_todo"])
