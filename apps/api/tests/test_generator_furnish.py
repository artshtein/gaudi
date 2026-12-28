"""Сборка расстановки в DesignModel и ревью моделью (план G2, задача 6)."""

import json

import httpx

from app.core.config import Settings
from app.generator import furnish, review
from app.generator.analyze import analyze
from app.generator.cases import build_case, review_sample
from app.generator.checks import footprint
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.place import ROTATION
from app.llm.client import LlmClient

NO_LLM = LlmClient(Settings(llm_provider="none"))


def ctx_for(slug: str, family: str, pkg: dict | None = None):
    pkg = pkg or build_case(slug, family)
    return make_context(pkg, empty_design("case", 1, 1, ""))


def test_furnish_fills_design() -> None:
    ctx = ctx_for("demo-2k-54", "family_2kids_cat")
    res = furnish.run(ctx, NO_LLM)
    d = ctx.design
    assert d.furniture and d.zones and d.kitchen is not None
    zones = {z.id for z in d.zones}
    assert all(f.zone_id in zones for f in d.furniture if f.zone_id)
    assert len({f.id for f in d.furniture}) == len(d.furniture)
    rooms = {r.id: r for r in ctx.model.rooms}
    plans = res.plans
    for f in d.furniture:
        assert f.room_id in rooms
        r = footprint(f)
        assert r.overlap(plans[f.room_id].rect) == r.area
    # модули гарнитура смотрят от своей стены (D-031)
    for f in d.furniture:
        if f.type.startswith("kitchen_") and f.against_wall:
            sides = {wid: side for side, wid in plans[f.room_id].wall_ids.items()}
            assert ROTATION[sides[f.against_wall]] == f.rotation


def test_no_llm_picks_best_and_leaves_todo() -> None:
    ctx = ctx_for("demo-2k-54", "couple_euro2")
    res = furnish.run(ctx, NO_LLM)
    assert res.reviewed == 0
    assert any("без ревью модели" in t for t in ctx.design.designer_todo)


def test_review_replay_fixture() -> None:
    plan, variants = review_sample()
    llm = LlmClient(Settings(llm_provider="replay"))
    idx, why = review.pick(plan, variants, llm)
    assert why, "фикстура не нашлась: перезаписать make llm-record"
    assert 0 <= idx < review.TOP and "—" not in why


def test_review_skips_service_rooms() -> None:
    plan, variants = review_sample()
    plan.room = plan.room.model_copy(update={"type": "bathroom"})
    assert review.pick(plan, variants, LlmClient(Settings(llm_provider="replay"))) == (0, "")


def test_review_rejects_out_of_range_answer() -> None:
    plan, variants = review_sample()

    def reply(request: httpx.Request) -> httpx.Response:
        content = json.dumps({"id": 7, "why": "любой"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 5}},
        )

    llm = LlmClient(
        Settings(llm_provider="deepseek", deepseek_api_key="test"),
        transport=httpx.MockTransport(reply),
    )
    assert review.pick(plan, variants, llm) == (0, "")


def test_no_pii_reaches_llm() -> None:
    pkg = build_case("demo-2k-54", "couple_euro2")
    pkg["client"] = {
        "user_id": "u1",
        "name": "Анна Тестовая",
        "email": "anna.test@example.com",
        "phone": "+7 999 123-45-67",
        "city": "spb",
    }
    sent: list[str] = []

    def reply(request: httpx.Request) -> httpx.Response:
        sent.append(request.content.decode())
        content = json.dumps({"id": 1, "why": "проход шире"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 5}},
        )

    llm = LlmClient(
        Settings(llm_provider="deepseek", deepseek_api_key="test"),
        transport=httpx.MockTransport(reply),
    )
    ctx = ctx_for("", "", pkg)
    res = furnish.run(ctx, llm)
    assert sent and res.reviewed > 0
    body = "\n".join(sent)
    for secret in ("Анна", "Тестовая", "anna.test", "999 123", "u1"):
        assert secret not in body


def test_complex_room_goes_to_designer() -> None:
    ctx = ctx_for("demo-2k-54", "couple_euro2")
    plans = analyze(ctx.model)
    bedroom = next(p for p in plans.values() if p.room.type == "bedroom")
    orig = furnish.analyze

    def fake(m):
        out = orig(m)
        out[bedroom.room.id].has_zone = False
        return out

    furnish.analyze = fake  # type: ignore[assignment]
    try:
        furnish.run(ctx, NO_LLM)
    finally:
        furnish.analyze = orig  # type: ignore[assignment]
    assert not [f for f in ctx.design.furniture if f.room_id == bedroom.room.id]
    assert any("сложной формы" in t for t in ctx.design.designer_todo)


def test_zoning_retry_fits_required_furniture() -> None:
    """В лучшем по оценке зонировании мебель не помещается: берётся то, где помещается вся."""
    ctx = ctx_for("demo-3k-68", "family_2kids_cat")
    res = furnish.run(ctx, NO_LLM)
    assert res.missing == []
    assert any("помещается вся обязательная мебель" in n for n in res.soft)
    assert any(f.type == "desk" for f in ctx.design.furniture)
