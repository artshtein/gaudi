"""Обмерный план клиенту до анкеты и заказа (SPEC 5.4, P1): тот же лист 3, свой штамп."""

import uuid
from urllib.parse import quote
from xml.etree import ElementTree

import pymupdf
import pytest

from app.core.config import Settings
from app.domain.apartment.model import ApartmentModel
from app.generator.cases import build_case
from app.generator.drawing.sheet import SheetMeta, new_document, new_sheet
from app.generator.pipeline import field_rect, generate
from app.generator.sheets import measure
from app.llm.client import LlmClient
from app.services.measure_sheet import build_sheet
from tests.conftest import API, new_project, register, template_id

KINDS = ["pdf", "png", "svg"]


def _with_plan(c) -> str:
    register(c, name="Анна Приметная")
    r = c.post(
        f"{API}/projects",
        json={"city": "spb", "title": "Гнездо", "address": "Тайная улица, 7"},
    )
    pid = r.json()["id"]
    c.post(
        f"{API}/projects/{pid}/plan/from-template",
        json={"template_id": template_id(c, "Двухкомнатная")},
    )
    return pid


def _url(pid: str, kind: str) -> str:
    return f"{API}/projects/{pid}/apartment/measure.{kind}"


def _text(pdf: bytes) -> str:
    with pymupdf.open("pdf", pdf) as d:
        return " ".join(d[0].get_text().split())


def test_pdf_is_one_a3_sheet_before_brief(client) -> None:
    pid = _with_plan(client)
    r = client.get(_url(pid, "pdf"))
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert quote("Обмерный план.pdf") in r.headers["content-disposition"]
    assert "no-store" in r.headers["cache-control"]
    with pymupdf.open("pdf", r.content) as d:
        assert d.page_count == 1
        assert (round(d[0].rect.width / 72 * 25.4), round(d[0].rect.height / 72 * 25.4)) == (
            420,
            297,
        )
    text = _text(r.content)
    for part in (
        "Обмерный план с экспликацией",
        "Экспликация помещений",
        "Условные обозначения",
        "Примечание",
        "Масштаб 1:50",
        "Лист 1 из 1",
        "Версия 1, черновик",
    ):
        assert part in text, part
    assert "Концепция" not in text


def test_no_personal_data_on_sheet(client) -> None:
    """D-009: ни имени, ни адреса, ни названия проекта, которое клиент вписал сам."""
    pid = _with_plan(client)
    text = _text(client.get(_url(pid, "pdf")).content)
    assert pid.replace("-", "")[:8].upper() in text
    for secret in ("Приметная", "Тайная", "Гнездо", "anna@example.com"):
        assert secret not in text


def test_png(client) -> None:
    pid = _with_plan(client)
    r = client.get(_url(pid, "png"))
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert quote("Обмерный план.png") in r.headers["content-disposition"]
    pix = pymupdf.Pixmap(r.content)
    assert pix.width > 3000 and pix.width / pix.height == pytest.approx(420 / 297, abs=0.01)


def test_svg_is_vector_with_outlined_text(client) -> None:
    pid = _with_plan(client)
    r = client.get(_url(pid, "svg"))
    assert r.status_code == 200 and r.headers["content-type"] == "image/svg+xml"
    assert quote("Обмерный план.svg") in r.headers["content-disposition"]
    root = ElementTree.fromstring(r.content)  # noqa: S314 свой файл
    assert root.tag.endswith("svg")
    tags = {e.tag.rsplit("}", 1)[-1] for e in root.iter()}
    assert "path" in tags and not tags & {"text", "image", "script"}
    # имени и адреса нет и в служебных данных файла
    assert not any(s in r.text for s in ("Приметная", "Тайная", "Гнездо"))


def test_sheet_follows_saved_edits_and_confirmation(client) -> None:
    pid = _with_plan(client)
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    a["model"]["rooms"][0]["name"] = "Зимний сад"
    r = client.put(
        f"{API}/projects/{pid}/apartment", json={"model": a["model"], "base_version": a["version"]}
    )
    assert r.status_code == 200, r.text
    assert "Зимний сад" in _text(client.get(_url(pid, "pdf")).content)
    client.post(
        f"{API}/projects/{pid}/apartment/confirm", json={"base_version": r.json()["version"]}
    )
    assert "подтверждён" in _text(client.get(_url(pid, "pdf")).content)


@pytest.mark.parametrize("kind", KINDS)
def test_foreign_project_404(client, make_client, kind: str) -> None:
    pid = _with_plan(client)
    other = make_client()
    assert other.get(_url(pid, kind)).status_code == 401
    register(other, "other@example.com", name="Борис")
    assert other.get(_url(pid, kind)).status_code == 404


@pytest.mark.parametrize("kind", KINDS)
def test_no_plan_and_recognizing_404(client, kind: str) -> None:
    from app.db.base import session_scope
    from app.db.models import Project

    register(client)
    pid = new_project(client)
    assert client.get(_url(pid, kind)).status_code == 404
    client.post(
        f"{API}/projects/{pid}/plan/from-template", json={"template_id": template_id(client)}
    )
    assert client.get(_url(pid, kind)).status_code == 200
    with session_scope() as db:
        db.get(Project, uuid.UUID(pid)).status = "plan_recognizing"
    assert client.get(_url(pid, kind)).status_code == 404


@pytest.mark.parametrize("kind", KINDS)
def test_empty_plan_explains_what_to_do(client, kind: str) -> None:
    register(client)
    pid = new_project(client)
    client.post(f"{API}/projects/{pid}/plan/manual", json={})
    r = client.get(_url(pid, kind))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "plan_empty"


def _model(slug: str = "demo-2k-54") -> ApartmentModel:
    return ApartmentModel.model_validate(build_case(slug, "couple_euro2")["apartment"]["model"])


def test_same_drawing_as_in_order_package() -> None:
    """Поле чертежа и колонка справа совпадают с листом 3 пакета до пикселя, разный только штамп.
    Лист пакета сохраняет строку «Концепция»."""
    pkg = build_case("demo-2k-54", "couple_euro2")
    order_pdf = generate(pkg, LlmClient(Settings(llm_provider="none"))).pdf
    own = build_sheet(_model(), code="ABCDEF12", version=1, confirmed=True, date="25.12.2026")
    probe = new_document()
    _, lay = new_sheet(probe, SheetMeta(1, 1, "", None, "", "", ""))
    with pymupdf.open("pdf", order_pdf) as a, pymupdf.open("pdf", own) as b:
        for area in (lay.field, lay.side):
            # на границе области лежит общая линия со штампом: отступаем на толщину рамки
            clip = pymupdf.Rect(area.x0 + 2, area.y0 + 2, area.x1 - 2, area.y1 - 2)
            pa, pb = (d.get_pixmap(dpi=150, clip=clip) for d in (a[2], b[0]))
            assert pa.samples == pb.samples
        stamp = a[2].get_text(clip=lay.stamp)
        assert "Концепция" in stamp and pkg["concept"]["name"] in " ".join(stamp.split())


def test_huge_plan_stays_inside_field() -> None:
    """Полотно редактора до 50 м: мельче 1:100 печатаем только клиенту, в пакете ряд прежний."""
    from app.domain.apartment.geometry import recompute
    from app.generator.context import PlanContext

    m = _model()
    for w in m.walls:
        for p in (w.start, w.end):
            p.x, p.y = p.x * 4, p.y * 4
    m = recompute(m)
    assert measure.scale_for(PlanContext(m), field_rect()) == 100
    pdf = build_sheet(m, code="X", version=1, confirmed=False, date="25.12.2026")
    assert "Масштаб 1:150" in _text(pdf)
