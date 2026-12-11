"""Тексты шага 10: «что проверить по месту», «почему так», проверка чисел в ответе LLM (G6, задача 3)."""

from typing import Any

from app.core.config import Settings
from app.generator import texts
from app.generator.analyze import analyze
from app.generator.cases import build_case
from app.generator.context import make_context
from app.generator.furnish import Furnished
from app.generator.pipeline import generate
from app.llm.client import LlmClient

NO_LLM = Settings(llm_provider="none")


class FakeLlm:
    """Отвечает заданной функцией от входа, как будто это DeepSeek."""

    provider = "fake"

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.seen: list[dict[str, Any]] = []

    def ask(self, task: str, tier: str, system: str, user: dict[str, Any], out: Any) -> Any:
        self.seen.append(user)
        return out.model_validate(self.answer(user))


_DONE: dict[str, Any] = {}


def _ctx() -> Any:
    """Готовый проект без текстов: тексты пересобираем сами."""
    if "r" not in _DONE:
        _DONE["r"] = generate(build_case("demo-2k-54", "family_2kids_cat"), LlmClient(NO_LLM))
    design = _DONE["r"].design.model_copy(deep=True)
    design.site_checks, design.notes = [], []
    ctx = make_context(build_case("demo-2k-54", "family_2kids_cat"), design)
    return ctx, Furnished(plans=analyze(ctx.model))


def test_numbers_ok_rejects_invented_number() -> None:
    src = {"facts": {"rooms": [{"ceiling_mm": 2590}]}, "checks": ["высота 2590 мм"]}
    assert texts.numbers_ok("Потолок 2590 мм, проверьте", src)
    assert not texts.numbers_ok("Потолок 2,8 м, проверьте", src)
    assert not texts.numbers_ok("Отступ 15 см", src)


def test_templates_without_llm() -> None:
    ctx, res = _ctx()
    texts.run(ctx, res.plans, res.why, LlmClient(NO_LLM))
    checks = ctx.design.site_checks
    assert len(checks) >= 5
    assert {c.split(": ")[0] for c in checks} == {"Замеры", "Инженерия", "Отделка"}
    notes = [n for n in ctx.design.notes if n.sheet == "31"]
    assert notes and all(n.text.split(": ", 1)[1] for n in notes)
    assert not any("sleep" in n.text or "kids_play" in n.text for n in notes)


def test_llm_rewrite_accepted_and_rejected() -> None:
    ctx, res = _ctx()

    def polite(user: dict[str, Any]) -> dict[str, Any]:
        return {"checks": [f"Пожалуйста: {c}" for c in user["checks"]], "why": user["why"]}

    texts.run(ctx, res.plans, res.why, FakeLlm(polite))  # type: ignore[arg-type]
    assert all("Пожалуйста" in c for c in ctx.design.site_checks)

    ctx2, res2 = _ctx()

    def liar(user: dict[str, Any]) -> dict[str, Any]:
        out = polite(user)
        out["checks"][0] += " Потолок 2,8 м."
        return out

    texts.run(ctx2, res2.plans, res2.why, FakeLlm(liar))  # type: ignore[arg-type]
    assert not any("Пожалуйста" in c for c in ctx2.design.site_checks)  # остались шаблоны

    ctx3, res3 = _ctx()
    texts.run(ctx3, res3.plans, res3.why, FakeLlm(lambda u: {"checks": u["checks"][:1], "why": {}}))  # type: ignore[arg-type]
    assert len(ctx3.design.site_checks) > 1  # пункты потеряны: ответ не принят


def test_payload_has_no_personal_data() -> None:
    ctx, res = _ctx()
    res.why[next(iter(res.plans))] = "Иван, звоните +7 999 123-45-67 или ivan@example.com"
    llm = FakeLlm(lambda u: {"checks": u["checks"], "why": u["why"]})
    texts.run(ctx, res.plans, res.why, llm)  # type: ignore[arg-type]
    sent = str(llm.seen[0])
    assert "ivan@example.com" not in sent and "123-45-67" not in sent
