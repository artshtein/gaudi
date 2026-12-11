"""Пишет OpenAPI-схему в файл (по умолчанию apps/web/lib/api/openapi.json)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.main import create_app

out = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else Path(__file__).parents[2] / "web/lib/api/openapi.json"
)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + "\n")
print(f"OpenAPI → {out}")

from app.domain.apartment.model import ApartmentModel  # noqa: E402

schema_path = Path(__file__).parents[3] / "packages/apartment-schema/apartment.schema.json"
schema_path.parent.mkdir(parents=True, exist_ok=True)
schema = ApartmentModel.model_json_schema(by_alias=True)
schema["$id"] = "https://gaudi/apartment.schema.json"
schema["title"] = "ApartmentModel v1 (мм, ось Y вниз)"
schema_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n")
print(f"JSON Schema → {schema_path}")

# DesignModel генератора (docs/GENERATOR.md 2.1)
from app.generator.design import DesignModel  # noqa: E402

design_path = Path(__file__).parents[3] / "packages/design-schema/design.schema.json"
design_path.parent.mkdir(parents=True, exist_ok=True)
dschema = DesignModel.model_json_schema()
dschema["$id"] = "https://gaudi/design.schema.json"
dschema["title"] = "DesignModel v1 (мм, ось Y вниз)"
design_path.write_text(json.dumps(dschema, ensure_ascii=False, indent=2) + "\n")
print(f"JSON Schema → {design_path}")

# Общие фикстуры геометрии: фронт сверяет свой расчёт площадей с бэкендом (features/editor/geometry)
import yaml  # noqa: E402

from app.domain.apartment.builder import build  # noqa: E402
from app.domain.apartment.geometry import total_area_m2  # noqa: E402

fixtures = Path(__file__).parents[3] / "packages/apartment-schema/fixtures"
fixtures.mkdir(parents=True, exist_ok=True)
specs = yaml.safe_load((Path(__file__).parents[3] / "packages/templates/demo.yaml").read_text())
for t in specs["templates"]:
    m = build(t)
    data = {"model": m.model_dump(mode="json", by_alias=True), "total_area_m2": total_area_m2(m)}
    (fixtures / f"{t['slug']}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    )
print(f"Фикстуры геометрии → {fixtures}")

# Анкета: развёрнутый конфиг и эталон логики для фронта (features/brief/logic.test.ts)
from app.domain.brief.config import load_config  # noqa: E402
from app.domain.brief.state import derived, visible_questions  # noqa: E402

brief_dir = Path(__file__).parents[3] / "packages/brief"
(brief_dir / "brief.json").write_text(
    json.dumps(load_config(), ensure_ascii=False, indent=2) + "\n"
)
families = yaml.safe_load((brief_dir / "fixtures/families.yaml").read_text())["families"]
expected = [
    {
        "id": f["id"],
        "plan": f["plan"],
        "answers": f["answers"],
        "derived": derived(f["answers"], f["plan"]),
        "visible": visible_questions(f["answers"], f["plan"]),
    }
    for f in families
]
(brief_dir / "fixtures/families.expected.json").write_text(
    json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
)
print(f"Анкета → {brief_dir}")
