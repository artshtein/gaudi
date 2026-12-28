"""Ответы анкеты → BriefProfile (docs/BRIEF.md, раздел «Профиль»)."""

from typing import Any

from app.domain.brief import photos
from app.domain.brief.config import AUTO, load_config, questions
from app.domain.brief.logic import apply
from app.domain.brief.state import context, resolve

EMPTY_IDS = {"none", "nothing"}
LIST_TYPES = {"multi", "rank", "palette", "pairs", "photos"}
PROFILE_VERSION = "1.0"


def _set(d: dict[str, Any], path: str, value: Any) -> None:
    *head, last = path.split(".")
    for k in head:
        d = d.setdefault(k, {})
    d[last] = value


def _default(q: dict[str, Any], ctx: dict[str, Any]) -> Any:
    if "default_if" in q:
        return apply(q["default_if"], ctx)
    if "default" in q:
        return q["default"]
    return [] if q["type"] in LIST_TYPES else None


def _map_value(q: dict[str, Any], v: Any, palette: dict[str, str]) -> Any:
    opts = {o["id"]: o for o in q.get("options", [])}
    t = q["type"]
    if t == "single":
        if v is None or v == AUTO:
            return v
        return opts[v].get("value", v) if v in opts else v
    if t in ("multi", "rank"):
        return [
            opts[x].get("value", x) if x in opts else x for x in (v or []) if x not in EMPTY_IDS
        ]
    if t == "palette":
        return [palette.get(x, x) for x in (v or [])]
    if t == "photos":
        return photos.stored(v)
    if t == "pairs":
        return [x for x in (v or []) if x is not None]
    if t == "people":
        return [
            {k: p[k] for k in ("role", "age", "gender") if p.get(k) is not None} for p in v or []
        ]
    return v


def normalize(answers: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    palette = {c["id"]: c["hex"] for c in cfg["palette"]}
    vis, effective = resolve(answers, plan)
    ctx = context(effective, plan)
    d = ctx["derived"]
    visible = set(vis)
    profile: dict[str, Any] = {"profile_version": PROFILE_VERSION, "config_version": cfg["version"]}
    defaults_used: list[str] = []

    for _, q in questions(cfg):
        qid, t = q["id"], q["type"]
        if qid not in visible:
            value: Any = [] if t in LIST_TYPES else None
        elif t == "rooms":
            value = [{"type": k, "mode": m} for k, m in d["rooms"].items() if m != "none"]
            if qid not in effective or effective[qid] == AUTO:
                defaults_used.append(qid)
        else:
            raw = effective.get(qid)
            if raw is None or raw == AUTO:
                raw = _default(q, ctx)
                defaults_used.append(qid)
            value = _map_value(q, raw, palette)
        _set(profile, q["maps_to"], value)

    h = profile["household"]
    h.update(
        adults_count=d["adults_count"],
        kids_count=d["kids_count"],
        elderly_count=d["elderly_count"],
    )
    tech = profile["climate"].pop("tech", []) or []
    profile["climate"]["leak_protection"] = "leak" in tech
    profile["climate"]["smart_home"] = [x for x in tech if x != "leak"]
    profile["power"]["usb"] = True
    profile["kitchen"]["dining_daily_derived"] = d["people_count"]
    profile["living"]["seats_derived"] = d["people_count"] + 1 if "living" in profile else None
    profile["notes"]["free_text_structured"] = []
    profile["defaults_used"] = defaults_used
    return profile
