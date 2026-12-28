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
    first, *rest = ctx2.design.site_checks
    assert "Пожалуйста" not in first and "2,8" not in first  # выдуманное число: шаблон
    assert rest and all("Пожалуйста" in c for c in rest)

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


def test_numbers_checked_per_item() -> None:
    """Число из соседнего пункта (высота 2590) в пункте про кухню не проходит."""
    ctx, res = _ctx()

    def swap(user: dict[str, Any]) -> dict[str, Any]:
        out = {"checks": list(user["checks"]), "why": user["why"]}
        i = next(i for i, c in enumerate(out["checks"]) if "вентканал" in c)
        out["checks"][i] = "Пожалуйста: кухня 2590 мм, проверьте вентканал."
        return out

    texts.run(ctx, res.plans, res.why, FakeLlm(swap))  # type: ignore[arg-type]
    assert not any("Пожалуйста" in c for c in ctx.design.site_checks)


def test_review_text_filtered() -> None:
    ctx, res = _ctx()
    rid = next(r for r, p in res.plans.items() if p.room.type == "bedroom")
    res.why[rid] = "Кровать у глухой восточной стены"
    texts.run(ctx, res.plans, res.why, LlmClient(NO_LLM))
    assert not any("восточн" in n.text for n in ctx.design.notes)
    ctx2, res2 = _ctx()
    res2.why[rid] = "Проходы ~1000 мм"
    texts.run(ctx2, res2.plans, res2.why, LlmClient(NO_LLM))
    assert not any("1000" in n.text for n in ctx2.design.notes)
    ctx4, res4 = _ctx()
    res4.why[rid] = "Кровать у стены E"
    texts.run(ctx4, res4.plans, res4.why, LlmClient(NO_LLM))
    assert not any("стены E" in n.text for n in ctx4.design.notes)
    ctx3, res3 = _ctx()
    res3.why[rid] = "Кровать изголовьем к глухой стене, у окна рабочее место"
    texts.run(ctx3, res3.plans, res3.why, LlmClient(NO_LLM))
    assert any("изголовьем к глухой стене" in n.text for n in ctx3.design.notes)


def test_why_has_reasons() -> None:
    ctx, res = _ctx()
    texts.run(ctx, res.plans, res.why, LlmClient(NO_LLM))
    notes = [n.text for n in ctx.design.notes if n.sheet == "31"]
    assert any("потому что" in t and "кровати" in t for t in notes)
    assert all("розеток проекта" not in c for c in ctx.design.site_checks)


def test_room_names_sent_as_aliases() -> None:
    ctx, res = _ctx()
    rid = next(r for r, p in res.plans.items() if p.room.type == "bathroom_combined")
    ctx.model = ctx.model.model_copy(deep=True)
    next(r for r in ctx.model.rooms if r.id == rid).name = "Ванная Маши"
    llm = FakeLlm(lambda u: {"checks": u["checks"], "why": u["why"]})
    texts.run(ctx, res.plans, res.why, llm)  # type: ignore[arg-type]
    assert "Маши" not in str(llm.seen[0]) and "Помещение" in str(llm.seen[0])
    assert any(
        "Ванная Маши" in t for t in [*ctx.design.site_checks, *(n.text for n in ctx.design.notes)]
    )


def test_llm_none_keeps_templates_and_todo() -> None:
    ctx, res = _ctx()
    before = list(ctx.design.designer_todo)

    class Silent(FakeLlm):
        def ask(self, *a: Any, **k: Any) -> Any:
            return None

    texts.run(ctx, res.plans, res.why, Silent(None))  # type: ignore[arg-type]
    assert ctx.design.site_checks and ctx.design.designer_todo == before


def test_plural() -> None:
    assert [
        texts.plural(n, "автомат", "автомата", "автоматов") for n in (1, 3, 11, 21, 22, 25)
    ] == [
        "автомат",
        "автомата",
        "автоматов",
        "автомат",
        "автомата",
        "автоматов",
    ]


def test_alias_without_quotes_rejected() -> None:
    """LLM сняла «» с псевдонима: ответ отклонён, «Помещение А» на лист не попадает."""
    ctx, res = _ctx()

    def strip(user: dict[str, Any]) -> dict[str, Any]:
        return {
            "checks": [c.replace("«", "").replace("»", "") for c in user["checks"]],
            "why": user["why"],
        }

    texts.run(ctx, res.plans, res.why, FakeLlm(strip))  # type: ignore[arg-type]
    shown = [*ctx.design.site_checks, *(n.text for n in ctx.design.notes)]
    assert not any("Помещение" in t for t in shown)
    assert any("«" in c for c in ctx.design.site_checks)  # остались шаблоны


def test_declined_alias_falls_back_to_template() -> None:
    """«в Помещении Д» обратно в название не превратить: этот пункт остаётся шаблоном."""
    ctx, res = _ctx()

    def decline(user: dict[str, Any]) -> dict[str, Any]:
        first = "Проверьте стояк в «Помещении А»."
        return {"checks": [first, *(f"Пожалуйста: {c}" for c in user["checks"][1:])], "why": {}}

    texts.run(ctx, res.plans, res.why, FakeLlm(decline))  # type: ignore[arg-type]
    first, *rest = ctx.design.site_checks
    assert "Помещени" not in first and first.endswith(".")
    assert all("Пожалуйста" in c for c in rest)
    assert not any("Помещение " in n.text for n in ctx.design.notes)


def test_cardinal_lowercase_latin_ok() -> None:
    assert texts.CARDINAL.search("у стены E") and texts.CARDINAL.search("восточная стена")
    assert not texts.CARDINAL.search("модель s и e-mail")


def test_site_texts_replay_fixture() -> None:
    """Записанный ответ DeepSeek (make llm-record) находится по ключу, проходит проверки
    и не оставляет псевдонимов. Три разных падения, три разных причины."""
    from app.generator.cases import texts_sample

    ctx, plans, missing = texts_sample()
    # расстановка ограничена и временем: под нагрузкой предмет может выпасть, тексты и ключ
    # тогда другие. Перезаписывать фикстуру в таком состоянии нельзя
    assert not missing, (
        f"расстановка demo-2k-54 потеряла предметы (машина под нагрузкой?): {missing}"
    )
    texts.run(ctx, plans, {}, LlmClient(Settings(llm_provider="none")))
    template = list(ctx.design.site_checks)

    ctx, plans, missing = texts_sample()
    assert not missing, f"вторая расстановка потеряла предметы (нагрузка?): {missing}"
    llm = LlmClient(Settings(llm_provider="replay"))
    found: list[bool] = []
    replay = llm._replay

    def spy(key, out):  # type: ignore[no-untyped-def]
        found.append((llm.fixtures / f"{key}.json").exists())
        return replay(key, out)

    llm._replay = spy  # type: ignore[method-assign]
    texts.run(ctx, plans, {}, llm)
    assert found == [True], (
        "вход site_texts изменился (шаблоны texts или расстановка demo-2k-54): если меняли их, "
        "перезапишите make llm-record на ненагруженной машине"
    )
    assert ctx.design.site_checks != template, "ответ из фикстуры отвергнут проверками _same"
    assert len(ctx.design.site_checks) == len(template)
    text = " ".join([*ctx.design.site_checks, *(n.text for n in ctx.design.notes)])
    assert "Помещение " not in text and "—" not in text
