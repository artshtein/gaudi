"""Справочные данные из packages/: демо-шаблоны ЖК и библиотека концепций."""

import logging
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Concept, ZhkTemplate
from app.domain.apartment.builder import build
from app.domain.apartment.geometry import total_area_m2
from app.domain.concepts import with_collages

log = logging.getLogger(__name__)


def seed_templates(db: Session) -> int:
    path = Path(get_settings().packages_dir) / "templates" / "demo.yaml"
    if not path.exists():
        return 0
    n = 0
    for t in yaml.safe_load(path.read_text())["templates"]:
        model = build(t)
        row = db.scalar(select(ZhkTemplate).where(ZhkTemplate.slug == t["slug"]))
        if row is None:
            row = ZhkTemplate(slug=t["slug"], published=True, is_demo=True)
            db.add(row)
        row.city = t["city"]
        row.developer = t["developer"]
        row.complex_name = t["complex_name"]
        row.rooms_count = t["rooms_count"]
        row.area_m2 = total_area_m2(model)
        row.model = model.model_dump(mode="json", by_alias=True)
        n += 1
    return n


def seed_concepts(db: Session) -> int:
    path = Path(get_settings().packages_dir) / "concepts" / "concepts.yaml"
    if not path.exists():
        return 0
    data = yaml.safe_load(path.read_text())
    slugs = set()
    for c in data["concepts"]:
        slugs.add(c["slug"])
        row = db.scalar(select(Concept).where(Concept.slug == c["slug"]))
        if row is None:
            row = Concept(slug=c["slug"])
            db.add(row)
        row.style = c["style"]
        row.data = with_collages(c)
        row.active = True
    for row in db.scalars(select(Concept).where(Concept.slug.not_in(slugs))):
        row.active = False
    return len(slugs)


def seed_all(db: Session) -> None:
    t = seed_templates(db)
    c = seed_concepts(db)
    db.commit()
    log.info("seed: templates=%s concepts=%s", t, c)
