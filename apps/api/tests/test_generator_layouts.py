"""Варианты расстановки комнаты и выбор дизайнера (D-092)."""

from sqlalchemy import select

from app.db.base import session_scope
from app.db.models import Design
from app.generator import layouts
from app.generator.cases import build_case, review_sample
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.pipeline import generate, prepare
from app.generator.sheets.concept import collage_image, image_path
from app.generator.sheets.zones import renamed
from app.generator.zoning import labels
from app.llm.client import LlmClient
from app.services import generation
from tests.conftest import API
from tests.test_generation import NO_LLM, _jobs, _ordered


def test_signature_depends_on_places_only() -> None:
    _, variants = review_sample()
    sigs = [layouts.signature(v) for v in variants]
    assert len(set(sigs)) == len(sigs) > 1
    variants[0].score += 100
    assert layouts.signature(variants[0]) == sigs[0]
    assert layouts.find(variants, sigs[1]) == 1 and layouts.find(variants, "нет") is None


def test_picked_layout_goes_into_project() -> None:
    pkg = build_case("demo-2k-54", "couple_euro2")
    first = generate(pkg, LlmClient(NO_LLM)).report["layouts"]
    room = next(r for r in first if len(r["options"]) > 1)
    assert not room["picked"] and room["chosen"] in [o["id"] for o in room["options"]]
    for o in room["options"]:  # предметы внутри комнаты: рисунок не вылезет за контур
        assert all(
            i["x"] >= 0
            and i["y"] >= 0
            and i["x"] + i["w"] <= room["w"]
            and i["y"] + i["h"] <= room["h"]
            for i in o["items"]
        )
    other = next(o["id"] for o in room["options"] if o["id"] != room["chosen"])
    r = generate({**pkg, "layout_picks": {room["room_id"]: other}}, LlmClient(NO_LLM))
    got = next(x for x in r.report["layouts"] if x["room_id"] == room["room_id"])
    assert got["picked"] and got["chosen"] == other
    assert not [t for t in r.report["designer_todo"] if "не повторилась" in t]

    lost = generate({**pkg, "layout_picks": {room["room_id"]: "deadbeef"}}, LlmClient(NO_LLM))
    assert [t for t in lost.report["designer_todo"] if "не повторилась" in t]


def test_rooms_and_parts_named_as_on_sheets() -> None:
    """Здесь спальня и гостиная меняются ролями: панель, замечания и листы зовут их одинаково."""
    ctx = make_context(build_case("demo-2k-54", "couple_euro2"), empty_design("case", 1, 1, ""))
    furnished, _, _ = prepare(ctx, LlmClient(NO_LLM))
    names = {r.id: r.name for r in renamed(ctx).rooms}
    assert {r["room_id"]: r["name"] for r in furnished.layouts}.items() <= names.items()
    assert {p.room.id: p.room.name for p in furnished.plans.values()} == names
    bedroom = next(r for r in furnished.layouts if r["name"] == "Спальня")
    labels = [i["label"] for i in bedroom["options"][0]["items"]]
    assert labels.count("двуспальная кровать") == 1 and labels.count("тумба") == 2


def test_bedroom_label_depends_on_family() -> None:
    kids, pair = {"household": {"kids_count": 2}}, {"household": {"kids_count": 0}}
    assert labels(["sleep_parents", "work"], kids) == ["спальня родителей", "рабочее место"]
    assert labels(["sleep_parents", "work"], pair) == ["спальня", "рабочее место"]
    assert labels(["sleep_elderly"], pair) == ["спальня старшего поколения"]
    # спят и взрослые, и старшее поколение: одна спальня, а не чья-то
    assert labels(["sleep_elderly", "sleep_parents", "living"], kids) == ["спальня", "гостиная"]


def test_collage_photo_follows_new_function() -> None:
    """Гостиная двушки стала спальней: на коллаже фото спальни, а не материалов."""
    ctx = make_context(build_case("demo-2k-54", "family_2kids_cat"), empty_design("case", 1, 1, ""))
    furnished, _, _ = prepare(ctx, LlmClient(NO_LLM))
    bed = next(f.room_id for f in ctx.design.furniture if f.type == "bed_double")
    plan = furnished.plans[bed]
    assert plan.room.type == "living"
    assert collage_image(ctx, plan) == image_path(ctx.concept, "bedroom") is not None


def test_two_kids_rooms_have_numbers() -> None:
    """Две детские: в щите, ведомости розеток и на листах они различаются."""
    ctx = make_context(build_case("demo-3k-68", "big_family_2k"), empty_design("case", 1, 1, ""))
    furnished, _, _ = prepare(ctx, LlmClient(NO_LLM))
    names = [r.name for r in renamed(ctx).rooms]
    assert {"Детская 1", "Детская 2"} <= set(names) and len(set(names)) == len(names)
    assert {p.room.name for p in furnished.plans.values()} == set(names)
    groups = [g.title for g in ctx.design.electric.groups]
    assert len(set(groups)) == len(groups)


def test_regenerate_with_layout(client, make_client, s3) -> None:
    oid, op = _ordered(client, make_client)
    generation.run(str(_jobs(oid)[0].id))
    v = op.get(f"{API}/admin/orders/{oid}/design").json()["design"]
    room = v["layouts"][0]
    url = f"{API}/admin/orders/{oid}/regenerate"
    other = next(o["id"] for o in room["options"] if o["id"] != room["chosen"])
    body = {"layout_picks": {room["room_id"]: other}}
    assert client.post(url, json=body).status_code == 403  # клиенту выбор недоступен
    bad = op.post(url, json={"layout_picks": {room["room_id"]: "deadbeef"}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unknown_layout"
    assert op.post(url, json=body).status_code == 200
    generation.run(str(_jobs(oid)[-1].id))
    with session_scope() as db:
        last = db.scalars(select(Design).order_by(Design.version.desc())).first()
        assert last is not None and last.version == 2
        got = next(x for x in last.report["layouts"] if x["room_id"] == room["room_id"])
    assert got["picked"] and got["chosen"] == other
