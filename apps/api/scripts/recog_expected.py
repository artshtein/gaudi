"""Эталон для набора распознавания: spec.yaml → expected.json (план R1, задача 7).

    uv run python scripts/recog_expected.py tests/recognition/dataset/vector-01

spec.yaml пишется руками по размерным цепочкам листа, мм, x вправо, y вниз, начало любое:
    walls:     [{a: [x, y], b: [x, y], t: 300}]      ось стены и толщина
    openings:  [{wall: 0, type: window, offset: 210, width: 1200, height: 2160, sill: 640}]
               offset от точки a стены до края проёма
    rooms:     [{at: [x, y], type: kitchen, name: Кухня, number: "01"}]  точка внутри помещения
"""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shapely.geometry import Point as SPoint
from shapely.geometry import Polygon

from app.domain.apartment.geometry import attach_nodes, detect_rooms, recompute
from app.domain.apartment.model import (
    ROOM_LABELS,
    ApartmentModel,
    Meta,
    Opening,
    Point,
    Room,
    Wall,
)
from app.recognition.rooms import set_wall_kinds

HEIGHTS = {"door": (2100, 0), "balcony_door": (2100, 0), "arch": (2100, 0), "window": (1500, 850)}


def build(spec: dict) -> ApartmentModel:
    walls = [
        Wall(
            id=f"w{i}",
            start=Point(x=w["a"][0], y=w["a"][1]),
            end=Point(x=w["b"][0], y=w["b"][1]),
            thickness=w["t"],
        )
        for i, w in enumerate(spec["walls"], 1)
    ]
    openings = []
    for i, o in enumerate(spec.get("openings", []), 1):
        h, sill = HEIGHTS[o["type"]]
        openings.append(
            Opening(
                id=f"o{i}",
                type=o["type"],
                wall_id=walls[o["wall"]].id,
                offset=o["offset"],
                width=o["width"],
                height=o.get("height", h),
                sill_height=o.get("sill", sill),
                swing=o.get("swing", "none"),
            )
        )
    model = ApartmentModel(meta=Meta(source="upload"), walls=walls, openings=openings)
    labels = spec.get("rooms", [])
    rooms = []
    for n, pts in enumerate(detect_rooms(model), 1):
        poly = Polygon([(p.x, p.y) for p in pts])
        lab = next((r for r in labels if poly.contains(SPoint(*r["at"]))), {})
        kind = lab.get("type", "other")
        rooms.append(
            Room(
                id=f"r{n}",
                number=lab.get("number"),
                name=lab.get("name", ROOM_LABELS[kind]),
                type=kind,
                polygon=pts,
            )
        )
    model.rooms = rooms
    set_wall_kinds(model)
    attach_nodes(model)
    recompute(model)
    return model


def main() -> None:
    case = Path(sys.argv[1])
    suffix = f"_{sys.argv[2]}" if len(sys.argv) > 2 else ""  # второй эталон: spec_<имя>.yaml
    spec = yaml.safe_load((case / f"spec{suffix}.yaml").read_text())
    model = build(spec)
    (case / f"expected{suffix}.json").write_text(
        model.model_dump_json(by_alias=True, indent=1) + "\n"
    )
    print(case.name, len(model.walls), "стен", len(model.openings), "проёмов")
    for r in model.rooms:
        print(f"  {r.number} {r.name}: {r.area_m2} м²")


if __name__ == "__main__":
    main()
