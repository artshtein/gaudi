"""Что уходит во внешнюю LLM (docs/GENERATOR.md 5.3): белый список полей, без ПДн."""

import copy
import re
from typing import Any

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
# +7 / 8, затем 10 цифр с пробелами, скобками и дефисами в любом месте
PHONE = re.compile(r"(?<!\d)(\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)")
CONCEPT_FIELDS = ("slug", "name", "style", "tone", "palette", "materials", "mood")


def scrub(text: str) -> str:
    return PHONE.sub("[телефон]", EMAIL.sub("[email]", text))


def scrub_tree(value: Any) -> Any:
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, list):
        return [scrub_tree(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub_tree(v) for k, v in value.items()}
    return value


def _profile(effective: dict[str, Any]) -> dict[str, Any]:
    """Профиль без картинок клиента и его свободного текста. Картинки во внешнюю LLM не уходят, а
    текст уходит только через mask() в services/notes.py: в нём бывают имена и адреса."""
    out = scrub_tree(effective)
    if isinstance(out.get("style"), dict):
        out["style"].pop("references", None)
    out.pop("notes", None)
    return out


def llm_payload(package: dict[str, Any]) -> dict[str, Any]:
    """Контекст проекта для LLM из OrderPackage. Ни user_id, ни сырых ответов анкеты, ни подложки."""
    model = copy.deepcopy(package["apartment"]["model"])
    meta = model.get("meta") or {}
    meta.pop("underlay", None)
    concept = package.get("concept") or {}
    return {
        "apartment": model,
        "profile": _profile(package["brief_profile"]["effective"]),
        "tz_sections": scrub_tree(
            [s for s in package.get("tz_sections", []) if s.get("id") != "notes"]
        ),
        "concept": {k: concept[k] for k in CONCEPT_FIELDS if k in concept},
        "city": (package.get("client") or {}).get("city"),
    }
