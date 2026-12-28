"""Распознавание R1, задача 6: загрузка векторного PDF ведёт по маршруту SPEC 6.5."""

import io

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
        ev = db.scalars(select(Event).where(Event.name == "recognition_done")).one()
        assert set(ev.props) == {"confidence", "engine", "duration_ms"}
    assert job.stage == "rooms"  # дошли до последнего этапа
    assert job.timings and {"scale", "walls", "openings", "rooms"} <= set(job.timings)


def _fake(monkeypatch, confidence: float, issues: list[dict], with_model: bool = True):
    real = pipeline.recognize_pdf

    def fake(pdf: bytes, page: int, on_step=None) -> Result:
        r = real(pdf, page, on_step)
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
    path = f"{API}/projects/{pid}/apartment"
    assert client.get(path).status_code == 404
    assert client.post(f"{path}/confirm", json={"base_version": 1}).status_code == 404
    with session_scope() as db:  # черновик есть, инженеру в помощь
        assert db.scalars(select(Apartment)).one().author == "recognition"


def test_client_opens_low_confidence_draft(client, make_client, s3, monkeypatch):
    """Клиент не ждёт инженера: открывает черновик с замечаниями, задача остаётся в очереди."""
    issue = {"code": "low_wall_confidence", "element_id": None, "text": "Проверьте контур"}
    _fake(monkeypatch, 0.0, [issue])
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, synth_pdf("demo-studio-27")[0])
    assert plan["draft_ready"] and not plan["has_apartment"]
    stranger = make_client()
    register(stranger, email="s@example.com")
    assert stranger.post(f"{API}/projects/{pid}/plan/draft").status_code == 404

    r = client.post(f"{API}/projects/{pid}/plan/draft")
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["has_apartment"] and not got["draft_ready"] and got["issues"] == [issue]
    assert got["job_status"] == "needs_operator"
    assert _step(client, pid) == "plan/review"
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    # новая версия: инженер, открывший черновик раньше, не затрёт правки клиента
    assert a["version"] == 2 and a["model"]["walls"]
    # повторный клик ничего не ломает
    assert client.post(f"{API}/projects/{pid}/plan/draft").status_code == 200
    assert client.get(f"{API}/projects/{pid}/apartment").json()["version"] == 2


def test_no_draft_to_open(client, s3, monkeypatch):
    _fake(monkeypatch, 0.0, [], with_model=False)
    register(client)
    pid = new_project(client)
    assert client.post(f"{API}/projects/{pid}/plan/draft").status_code == 409
    plan = _upload(client, pid, synth_pdf("demo-studio-27")[0])
    assert not plan["draft_ready"]
    r = client.post(f"{API}/projects/{pid}/plan/draft")
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_draft"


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


def _plan_png(size=(800, 600), skew: float = 0.0, fmt="PNG", exif_turn=False) -> bytes:
    """Комната с залитыми стенами (`tests.recognition.test_raster._room`)."""
    import io

    from PIL import Image, ImageDraw

    from tests.recognition.test_raster import _room

    img = Image.new("L", (800, 600), 255)
    _room(ImageDraw.Draw(img))
    d = ImageDraw.Draw(img)
    d.rectangle((380, 100, 400, 500), fill=0)  # перегородка: две комнаты
    if skew:
        img = img.rotate(skew, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    if size != (800, 600):
        img = img.resize(size)
    buf = io.BytesIO()
    if exif_turn:  # телефон: снимок лёжа, EXIF «повернуть на 90°»
        exif = Image.Exif()
        exif[0x0112] = 6
        img.rotate(90, expand=True).convert("RGB").save(buf, "JPEG", exif=exif)
    else:
        img.convert("RGB").save(buf, fmt)
    return buf.getvalue()


def _draft():
    with session_scope() as db:
        a = db.scalars(select(Apartment)).one()
        db.expunge(a)
        return a


def test_raster_image_draft_for_operator(client, s3):
    """R2.0, задача 5: картинка распознаётся черновиком, он у инженера, клиент ждёт."""
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, _plan_png(), mime="image/png")
    job = _job()
    assert job.engine == "raster" and job.status == "needs_operator"
    assert "scale_guess" in [i["code"] for i in job.issues]
    assert job.confidence is not None and job.confidence <= 0.5
    assert job.duration_ms is not None
    assert not plan["has_apartment"] and _step(client, pid) == "plan/processing"
    a = _draft()
    assert a.author == "recognition" and a.source_job_id == job.id
    assert len(a.model["walls"]) >= 4
    assert a.model["meta"]["underlay"]["key"].endswith("-underlay.png")
    with session_scope() as db:
        ev = db.scalars(select(Event).where(Event.name == "recognition_done")).one()
        assert ev.props["engine"] == "raster"


def test_raster_pdf_page_without_vectors(client, s3):
    """PDF со сканом (картинка на странице, векторов нет) распознаётся растром по
    подложке выбранной страницы."""
    register(client)
    pid = new_project(client)
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=600)
    page.insert_image(page.rect, stream=_plan_png())
    _upload(client, pid, doc.tobytes())
    job = _job()
    assert job.engine == "raster" and job.status == "needs_operator"
    assert len(_draft().model["walls"]) >= 4


def test_blank_image_no_walls(client, s3):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(buf, "PNG")
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, buf.getvalue(), mime="image/png")
    job = _job()
    assert job.engine == "raster" and job.status == "needs_operator"
    assert [i["code"] for i in job.issues] == ["not_a_plan"]
    assert not plan["has_apartment"]
    with session_scope() as db:
        assert db.scalars(select(Apartment)).all() == []


def test_skewed_scan_underlay_turned(client, s3):
    """Скан с наклоном: черновик выпрямлен, подложка повёрнута на тот же угол и лежит
    отдельным файлом (стены совпадают с ней)."""
    import io

    from PIL import Image

    register(client)
    pid = new_project(client)
    _upload(client, pid, _plan_png(skew=1.5), mime="image/png")
    key = _draft().model["meta"]["underlay"]["key"]
    assert key.endswith("-underlay-deskew.png")
    turned = Image.open(io.BytesIO(storage.get_bytes(key)))
    plain = Image.open(io.BytesIO(storage.get_bytes(key.replace("-deskew", ""))))
    assert turned.width > plain.width and turned.mode == "RGB"
    assert turned.getpixel((1, 1)) == (255, 255, 255)  # поля белые, не красные


def test_phone_photo_exif_turned(client, s3):
    """Фото с телефона: EXIF поворачивает его до распознавания, подложка в той же
    ориентации, что и черновик."""
    import io

    from PIL import Image

    register(client)
    pid = new_project(client)
    _upload(client, pid, _plan_png(exif_turn=True), mime="image/jpeg")
    a = _draft()
    under = Image.open(io.BytesIO(storage.get_bytes(a.model["meta"]["underlay"]["key"])))
    assert under.width > under.height  # лёжа на снимке, по EXIF стоит как план
    assert len(a.model["walls"]) >= 4


def test_large_photo_downscaled(client, s3):
    import io

    from PIL import Image

    register(client)
    pid = new_project(client)
    _upload(client, pid, _plan_png(size=(4000, 3000)), mime="image/png")
    job = _job()
    assert job.engine == "raster" and job.duration_ms is not None
    under = Image.open(io.BytesIO(storage.get_bytes(_draft().model["meta"]["underlay"]["key"])))
    assert max(under.size) <= 2500


def test_raster_switched_off(client, s3, monkeypatch):
    """`recognition_raster=False` возвращает R0: сразу инженеру без черновика."""
    monkeypatch.setattr(get_settings(), "recognition_raster", False)
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, _plan_png(), mime="image/png")
    job = _job()
    assert job.engine == "none" and job.status == "needs_operator"
    assert not plan["has_apartment"]


def test_raster_draft_foreign_and_non_staff(make_client, s3, monkeypatch):
    """Черновик растра: чужой клиент получает 404, не инженер 403 на очереди и на
    взятии задачи."""
    owner, stranger, op = make_client(), make_client(), make_client()
    monkeypatch.setattr(get_settings(), "dev_staff_emails", ["operator@example.com"])
    register(owner, email="o@example.com")
    register(stranger, email="s@example.com")
    register(op, email="operator@example.com")
    pid = new_project(owner)
    _upload(owner, pid, _plan_png(), mime="image/png")
    job = _job()
    assert stranger.get(f"{API}/projects/{pid}/plan").status_code == 404
    assert stranger.get(f"{API}/projects/{pid}/apartment").status_code == 404
    assert owner.get(f"{API}/admin/plan-jobs").status_code == 403
    assert owner.post(f"{API}/admin/plan-jobs/{job.id}/take").status_code == 403
    assert stranger.post(f"{API}/admin/plan-jobs/{job.id}/take").status_code == 403
    draft = op.post(f"{API}/admin/plan-jobs/{job.id}/take")
    assert draft.status_code == 200 and draft.json()["author"] == "recognition"


def test_uses_chosen_page(client, s3):
    register(client)
    pid = new_project(client)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Титул")
    doc.insert_pdf(pymupdf.open("pdf", synth_pdf("demo-studio-27")[0]))
    plan = _upload(client, pid, doc.tobytes())
    assert plan["chosen_page"] is None and plan["job_status"] is None
    stale = client.post(
        f"{API}/projects/{pid}/plan/page",
        json={"page": 1, "source_id": "00000000-0000-0000-0000-000000000001"},
    )
    assert stale.status_code == 409
    r = client.post(
        f"{API}/projects/{pid}/plan/page", json={"page": 1, "source_id": plan["source_id"]}
    )
    assert r.status_code == 200 and r.json()["job_status"] == "done"
    assert r.json()["chosen_page"] == 1
    assert _job().engine == "vector"
    a = client.get(f"{API}/projects/{pid}/apartment").json()
    assert a["underlay_url"] and a["model"]["meta"]["underlay"]["key"].endswith("underlay1.png")
    assert a["model"]["meta"]["underlay"]["offset"]["x"] < 0
    retry = client.post(
        f"{API}/projects/{pid}/plan/page", json={"page": 1, "source_id": plan["source_id"]}
    )
    assert retry.status_code == 200 and _job().status == "done"


def test_user_edit_wins(client, s3, monkeypatch):
    register(client)
    pid = new_project(client)
    real = pipeline.recognize_pdf

    def slow(pdf: bytes, page: int, on_step=None) -> Result:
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


def test_new_upload_supersedes_running_recognition(client, s3, monkeypatch):
    register(client)
    pid = new_project(client)
    pdf = synth_pdf("demo-studio-27")[0]
    doc = pymupdf.open("pdf", pdf)
    png = doc[0].get_pixmap(dpi=40).tobytes("png")
    real = pipeline.recognize_pdf

    def replace_in_flight(data, page, on_step=None):
        _upload(client, pid, png, mime="image/png")
        return real(data, page)

    monkeypatch.setattr("app.services.recognition.recognize_pdf", replace_in_flight)
    plan = _upload(client, pid, pdf)
    assert plan["job_status"] == "needs_operator" and not plan["has_apartment"]
    assert _step(client, pid) == "plan/processing"
    with session_scope() as db:  # черновик только от новой картинки (растр), вектор отброшен
        jobs = {j.id: j.engine for j in db.scalars(select(RecognitionJob))}
        drafts = db.scalars(select(Apartment)).all()
        assert drafts and all(jobs[a.source_job_id] == "raster" for a in drafts)
        assert "vector" not in [jobs[a.source_job_id] for a in drafts]


def test_queue_failure_goes_to_operator(client, s3, monkeypatch):
    from redis.exceptions import ConnectionError
    from rq import Queue

    def unavailable(*args, **kwargs):
        raise ConnectionError("test queue unavailable")

    monkeypatch.setattr(get_settings(), "redis_url", "redis://localhost:6379/0")
    monkeypatch.setattr(Queue, "enqueue", unavailable)
    register(client)
    pid = new_project(client)
    plan = _upload(client, pid, synth_pdf("demo-studio-27")[0])
    assert plan["job_status"] == "needs_operator" and plan["underlay_url"]
    assert _job().issues[0]["code"] == "queue_unavailable"


def test_operator_cannot_take_running_job(client, make_client, s3, monkeypatch):
    op = make_client()
    monkeypatch.setattr(get_settings(), "dev_staff_emails", ["operator@example.com"])
    register(op, email="operator@example.com")
    register(client)
    pid = new_project(client)
    real = pipeline.recognize_pdf

    def while_running(data, page, on_step=None):
        job = _job()
        assert job.status == "running"
        for action in ("take", "done"):
            assert op.post(f"{API}/admin/plan-jobs/{job.id}/{action}").status_code == 409
        return real(data, page)

    monkeypatch.setattr("app.services.recognition.recognize_pdf", while_running)
    plan = _upload(client, pid, synth_pdf("demo-studio-27")[0])
    assert plan["job_status"] == "done" and plan["has_apartment"]


def test_operator_draft_hidden_until_returned(client, make_client, s3, monkeypatch):
    op = make_client()
    monkeypatch.setattr(get_settings(), "dev_staff_emails", ["operator@example.com"])
    register(op, email="operator@example.com")
    register(client)
    pid = new_project(client)
    _fake(monkeypatch, 0.7, [])
    assert _upload(client, pid, synth_pdf("demo-studio-27")[0])["has_apartment"]
    job = _job()
    draft = op.post(f"{API}/admin/plan-jobs/{job.id}/take").json()
    r = op.put(
        f"{API}/admin/projects/{pid}/apartment",
        json={"model": draft["model"], "base_version": draft["version"]},
    )
    assert r.status_code == 200 and r.json()["author"] == "operator"
    assert client.get(f"{API}/projects/{pid}/apartment").status_code == 404
    assert not client.get(f"{API}/projects/{pid}/plan").json()["has_apartment"]
    assert op.post(f"{API}/admin/plan-jobs/{job.id}/done").status_code == 200
    assert client.get(f"{API}/projects/{pid}/apartment").status_code == 200


def test_operator_sees_recognition_issues(client, make_client, s3, monkeypatch):
    """Ограждение балкона проверяет инженер, значит, замечание должно до него дойти."""
    op = make_client()
    monkeypatch.setattr(get_settings(), "dev_staff_emails", ["operator@example.com"])
    register(op, email="operator@example.com")
    register(client)
    pid = new_project(client)
    issue = {"code": "parapet_found", "element_id": None, "text": "Проверьте ограждение"}
    _fake(monkeypatch, 0.5, [issue, {"code": "internal"}])
    _upload(client, pid, synth_pdf("demo-studio-27")[0])
    take = f"{API}/admin/plan-jobs/{_job().id}/take"
    draft = op.post(take).json()
    assert draft["recognition_issues"] == [issue]
    body = {"model": draft["model"], "base_version": draft["version"]}
    assert op.put(f"{API}/admin/projects/{pid}/apartment", json=body).status_code == 200
    assert op.post(take).json()["recognition_issues"] == [issue]


def test_raster_job_superseded_by_new_upload(client, s3, monkeypatch):
    """Пока растр распознаётся, клиент выбрал планировку ЖК: черновик растра отброшен."""
    from app.recognition import pipeline as pl

    register(client)
    pid = new_project(client)
    tid = template_id(client)
    real = pl.recognize_image

    def slow(data, mm_per_px=None, on_step=None, area_m2=None):
        client.post(f"{API}/projects/{pid}/plan/from-template", json={"template_id": tid})
        return real(data, mm_per_px)

    monkeypatch.setattr("app.services.recognition.recognize_image", slow)
    _upload(client, pid, _plan_png(), mime="image/png")
    assert "superseded" in [i["code"] for i in _job().issues]
    with session_scope() as db:
        assert [a.author for a in db.scalars(select(Apartment))] == ["system"]


def test_transparent_png_on_white(client, s3):
    """PNG с прозрачным фоном: подложка белая, план распознаётся (ревью задачи 5)."""
    import io

    from PIL import Image

    plan = Image.open(io.BytesIO(_plan_png())).convert("L")
    rgba = Image.new("RGBA", plan.size, (0, 0, 0, 0))
    rgba.putalpha(plan.point(lambda v: 255 - v))  # чёрные стены, остальное прозрачно
    buf = io.BytesIO()
    rgba.save(buf, "PNG")
    register(client)
    pid = new_project(client)
    _upload(client, pid, buf.getvalue(), mime="image/png")
    a = _draft()
    under = Image.open(io.BytesIO(storage.get_bytes(a.model["meta"]["underlay"]["key"])))
    assert under.getpixel((5, 5)) == (255, 255, 255)
    assert len(a.model["walls"]) >= 4


def test_client_sees_stages_while_running(client, s3, monkeypatch):
    """SPEC 5.3: на экране ожидания видно, какой этап идёт."""
    register(client)
    pid = new_project(client)
    real, seen = pipeline.recognize_pdf, []

    def spy(pdf: bytes, page: int, on_step=None) -> Result:
        def step(name: str) -> None:
            on_step(name)
            p = client.get(f"{API}/projects/{pid}/plan").json()
            seen.append((p["job_status"], p["job_stage"]))

        seen.append(("running", client.get(f"{API}/projects/{pid}/plan").json()["job_stage"]))
        return real(pdf, page, step)

    monkeypatch.setattr("app.services.recognition.recognize_pdf", spy)
    done = _upload(client, pid, synth_pdf("demo-2k-54")[0])
    assert {s for s, _ in seen} == {"running"}
    assert list(dict.fromkeys(stage for _, stage in seen)) == [
        "scale",
        "walls",
        "openings",
        "rooms",
    ]
    assert done["job_status"] == "done" and done["job_stage"] is None


def test_tilted_photo_is_flattened(client, s3, monkeypatch):
    """Снимок под углом выпрямлен до распознавания: переснимать не просим, а инженер обводит
    уже ровную подложку."""
    from PIL import Image

    from app.recognition.pipeline import Result
    from tests.recognition.test_rectify import _camera, _sheet

    got = []

    def fake(data, on_step=None, area_m2=None):
        got.append(Image.open(io.BytesIO(data)).size)
        return Result(None, 0.0, [], {})

    monkeypatch.setattr("app.services.recognition.recognize_image", fake)
    register(client)
    pid = new_project(client)
    _, photo = _camera(_sheet("raster-02"), 15, -15, 3)
    buf = io.BytesIO()
    photo.convert("RGB").save(buf, "PNG")
    plan = _upload(client, pid, buf.getvalue(), mime="image/png")
    assert plan["job_status"] == "needs_operator" and plan["retake"] == []
    assert "-underlay-flat.png" in plan["underlay_url"]
    assert got and got[0] != photo.size


def test_client_area_sets_scale(client, s3):
    """Размеров на картинке нет: масштаб считаем по площади, которую назвал клиент (D-111)."""
    register(client)
    pid = new_project(client)
    url = f"{API}/projects/{pid}/plan"
    up = client.post(
        f"{url}/upload-url", json={"filename": "p.png", "content_type": "image/png", "size": 1000}
    ).json()
    storage.put_bytes(up["file_key"], _plan_png(), "image/png")
    bad = client.post(f"{url}/commit", json={"file_key": up["file_key"], "area_m2": 5})
    assert bad.status_code == 422
    r = client.post(
        f"{url}/commit", json={"file_key": up["file_key"], "area_m2": 48.5, "balcony_m2": 3}
    )
    assert r.status_code == 200, r.text
    codes = [i["code"] for i in _job().issues]
    assert "scale_area" in codes and "scale_guess" not in codes
    assert _draft().model["meta"]["declared_area_m2"] == 48.5


def test_bad_photo_asks_to_retake(client, s3):
    """Плохой снимок уходит инженеру, а клиент сразу видит, почему лучше переснять."""
    from PIL import Image, ImageFilter

    register(client)
    pid = new_project(client)
    img = Image.open(io.BytesIO(_plan_png((1600, 1200)))).filter(ImageFilter.GaussianBlur(9))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    plan = _upload(client, pid, buf.getvalue(), mime="image/jpeg")
    assert plan["job_status"] == "needs_operator"
    assert "photo_blurry" in [i["code"] for i in plan["retake"]]
    # хороший снимок взамен: прежняя задача снята, претензий нет
    plan = _upload(client, pid, _plan_png((1600, 1200)), mime="image/png")
    assert plan["job_status"] == "needs_operator" and plan["retake"] == []


def test_pdf_scan_is_not_called_a_photo(client, s3):
    """Скан внутри PDF клиент не снимал: советов про телефон нет."""
    register(client)
    pid = new_project(client)
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=600)
    page.insert_image(page.rect, stream=_plan_png((400, 300)))
    plan = _upload(client, pid, doc.tobytes())
    assert plan["job_status"] == "needs_operator"
    assert not [i for i in plan["retake"] if i["code"].startswith("photo_")]


def test_suggested_page_for_choice(client, s3):
    register(client)
    pid = new_project(client)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Dogovor")
    doc.insert_pdf(pymupdf.open("pdf", synth_pdf("demo-2k-54")[0]))
    plan = _upload(client, pid, doc.tobytes())
    assert plan["chosen_page"] is None and plan["suggested_page"] == 1
