"""Распознавание R1, задача 6: загрузка векторного PDF ведёт по маршруту SPEC 6.5."""

import pymupdf
import pytest
from sqlalchemy import select

from app.core import storage
from app.core.config import get_settings
from app.db.base import session_scope
from app.db.models import Apartment, Event, RecognitionJob
from app.recognition import pipeline
from app.recognition.pipeline import Result
from tests.conftest import API, new_project, register, template_id
from tests.recognition.synth import synth_pdf


@pytest.fixture(autouse=True)
def _inline(monkeypatch):
    monkeypatch.setattr(get_settings(), "recognition_inline", True)


def _upload(c, pid: str, data: bytes, page: int | None = None, mime="application/pdf") -> dict:
    up = c.post(
        f"{API}/projects/{pid}/plan/upload-url",
        json={"filename": "plan.pdf", "content_type": mime, "size": len(data)},
    ).json()
    storage.put_bytes(up["file_key"], data, mime)
    body: dict = {"file_key": up["file_key"]}
    if page is not None:
        body["page"] = page
    r = c.post(f"{API}/projects/{pid}/plan/commit", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _job():
    with session_scope() as db:
        j = db.scalars(select(RecognitionJob)).one()
        db.expunge(j)
        return j


def _step(c, pid: str) -> str:
    return c.get(f"{API}/projects/{pid}").json()["step"]["route"]


def test_vector_pdf_auto(client, s3):
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, synth_pdf("demo-2k-54")[0])
    assert plan["job_status"] == "done" and plan["has_apartment"]
    job = _job()
    assert job.engine == "vector" and job.status == "done" and job.confidence >= 0.85
    assert job.duration_ms is not None
    assert _step(client, pid) == "plan/review"
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    assert a["version"] == 1 and len(a["model"]["rooms"]) == 6
    with session_scope() as db:
        apt = db.scalars(select(Apartment)).one()
        assert apt.author == "recognition" and apt.source_job_id == job.id
        ev = db.scalars(select(Event).where(Event.name == "plan_recognized")).one()
        assert set(ev.props) == {"confidence", "engine"}


def _fake(monkeypatch, confidence: float, issues: list[dict], with_model: bool = True):
    real = pipeline.recognize_pdf

    def fake(pdf: bytes, page: int) -> Result:
        r = real(pdf, page)
        return Result(r.model if with_model else None, confidence, issues, r.timings)

    monkeypatch.setattr("app.services.recognition.recognize_pdf", fake)


def test_mid_confidence(client, s3, monkeypatch):
    issue = {"code": "opening_unsure", "element_id": "o3", "text": "Проверьте этот проём"}
    _fake(monkeypatch, 0.7, [issue])
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, synth_pdf("demo-studio-27")[0])
    assert plan["has_apartment"] and plan["job_status"] == "needs_operator"
    assert "инженер" in plan["job_message"] and "Проверьте" in plan["job_message"]
    assert _step(client, pid) == "plan/review"
    got = client.get(f"{API}/projects/{pid}/plan").json()
    assert got["issues"] == [issue]
    assert client.get(f"{API}/admin/plan-jobs").status_code in (401, 403)


def test_low_confidence_goes_to_operator(client, s3, monkeypatch):
    _fake(monkeypatch, 0.4, [{"code": "low_wall_confidence", "element_id": None, "text": "x"}])
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, synth_pdf("demo-studio-27")[0])
    assert not plan["has_apartment"] and plan["job_status"] == "needs_operator"
    assert plan["issues"] == []
    assert _step(client, pid) == "plan/processing"
    with session_scope() as db:  # черновик есть, инженеру в помощь
        assert db.scalars(select(Apartment)).one().author == "recognition"


def test_no_scale_goes_to_operator(client, s3):
    from tests.recognition.test_walls import _hatched_room

    register(client)
    pid = new_project(client)
    data = _hatched_room()
    plan = _upload(client, pid, data)
    job = _job()
    assert job.engine == "vector"  # штриховка даёт больше 200 отрезков
    assert [i["code"] for i in job.issues] == ["scale_unknown"]
    assert job.status == "needs_operator" and not plan["has_apartment"]
    assert _step(client, pid) == "plan/processing"


def test_raster_unchanged(client, s3):
    register(client)
    pid = new_project(client)
    doc = pymupdf.open("pdf", synth_pdf("demo-studio-27")[0])
    png = doc[0].get_pixmap(dpi=40).tobytes("png")
    plan = _upload(client, pid, png, mime="image/png")
    job = _job()
    assert job.engine == "none" and job.status == "needs_operator"
    assert not plan["has_apartment"]


def test_uses_chosen_page(client, s3):
    register(client)
    pid = new_project(client)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Титул")
    doc.insert_pdf(pymupdf.open("pdf", synth_pdf("demo-studio-27")[0]))
    plan = _upload(client, pid, doc.tobytes(), page=1)
    assert plan["chosen_page"] == 1 and plan["job_status"] == "done"
    job = _job()
    assert job.engine == "vector"


def test_user_edit_wins(client, s3, monkeypatch):
    register(client)
    pid = new_project(client)
    real = pipeline.recognize_pdf

    def slow(pdf: bytes, page: int) -> Result:
        # пока распознаём, клиент выбрал планировку ЖК
        client.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": tid})
        return real(pdf, page)

    tid = template_id(client)
    monkeypatch.setattr("app.services.recognition.recognize_pdf", slow)
    _upload(client, pid, synth_pdf("demo-studio-27")[0])
    job = _job()
    assert "superseded" in [i["code"] for i in job.issues]
    with session_scope() as db:
        apts = db.scalars(select(Apartment)).all()
        assert [a.author for a in apts] == ["system"]


def test_foreign_project_404(make_client, s3):
    owner, stranger = make_client(), make_client()
    register(owner, email="o@example.com")
    register(stranger, email="s@example.com")
    pid = new_project(owner)
    _upload(owner, pid, synth_pdf("demo-studio-27")[0])
    assert stranger.get(f"{API}/projects/{pid}/plan").status_code == 404
    r = stranger.post(f"{API}/projects/{pid}/plan/commit", json={"file_key": f"plans/{pid}/x"})
    assert r.status_code == 404
