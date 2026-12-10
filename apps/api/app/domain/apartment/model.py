"""ApartmentModel v1 (SPEC 4.2). Все координаты и размеры: целые миллиметры.

Ось X вправо, Y вниз (как на чертеже). JSON Schema для фронта и других языков генерируется
из этих моделей: packages/apartment-schema/apartment.schema.json (make gen).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(_M):
    x: int
    y: int


class Size(_M):
    w: int = Field(gt=0, description="мм")
    d: int = Field(gt=0, description="мм")


class Underlay(_M):
    """Подложка: картинка плана под векторным слоем (редактор)."""

    key: str
    width_mm: int = Field(default=12000, gt=0)
    offset: Point = Point(x=0, y=0)
    opacity: float = Field(default=0.5, ge=0, le=1)


class Meta(_M):
    source: Literal["upload", "template", "manual"] = "manual"
    template_id: str | None = None
    ceiling_height: int = Field(default=2700, ge=2000, le=5000, description="мм от чернового пола")
    ceiling_height_ref: Literal["rough_floor", "finish_floor"] = "rough_floor"
    declared_area_m2: float | None = None
    floor: int | None = None
    north_angle_deg: float | None = None
    underlay: Underlay | None = None


WallKind = Literal["exterior", "interior", "partition"]


class Wall(_M):
    id: str
    start: Point
    end: Point
    thickness: int = Field(ge=1, description="мм")
    height: int | None = None
    kind: WallKind = "interior"
    load_bearing: Literal["yes", "no", "unknown"] = "unknown"
    material: Literal["concrete", "brick", "gypsum", "block", "unknown"] = "unknown"
    confidence: float | None = Field(default=None, ge=0, le=1)


OpeningType = Literal["door", "window", "balcony_door", "arch"]
Swing = Literal["left_in", "right_in", "left_out", "right_out", "sliding", "none"]


class Opening(_M):
    id: str
    type: OpeningType
    wall_id: str
    offset: int = Field(ge=0, description="мм от начала стены до края проёма")
    width: int = Field(gt=0)
    height: int = Field(gt=0, description="h пр / h ок")
    sill_height: int = Field(default=0, ge=0, description="h под")
    swing: Swing = "none"
    radiator_below: bool = False
    confidence: float | None = Field(default=None, ge=0, le=1)


RoomType = Literal[
    "hallway",
    "corridor",
    "kitchen",
    "kitchen_living",
    "living",
    "bedroom",
    "kids",
    "office",
    "wardrobe",
    "storage",
    "bathroom",
    "toilet",
    "bathroom_combined",
    "laundry",
    "balcony",
    "loggia",
    "other",
]

WET_ROOMS = {"bathroom", "toilet", "bathroom_combined", "laundry", "kitchen", "kitchen_living"}
LIVING_ROOMS = {"living", "bedroom", "kids", "office", "kitchen_living"}
OUTDOOR_ROOMS = {"balcony", "loggia"}


class Room(_M):
    id: str
    number: str | None = None
    name: str
    type: RoomType
    polygon: list[Point] = Field(min_length=3, description="по осям стен")
    area_m2: float | None = Field(default=None, description="вычисляется, по внутренним граням")
    wet: bool = False
    confidence: float | None = Field(default=None, ge=0, le=1)


FixedType = Literal[
    "riser_sewer",
    "riser_water",
    "vent_shaft",
    "vent_hole",
    "column",
    "electric_panel",
    "lowvoltage_panel",
    "radiator",
    "convector",
    "gas_pipe",
    "ac_outlet",
    "water_meter",
]


class Fixed(_M):
    id: str
    type: FixedType
    position: Point
    size: Size
    rotation: int = 0
    wall_id: str | None = None
    room_id: str | None = None


class Dimension(_M):
    id: str
    from_: Point = Field(alias="from")
    to: Point
    value: int
    source: Literal["ocr", "computed", "user"] = "computed"
    offset: int = 600

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ApartmentModel(_M):
    schema_version: str = SCHEMA_VERSION
    units: Literal["mm"] = "mm"
    meta: Meta = Meta()
    walls: list[Wall] = []
    openings: list[Opening] = []
    rooms: list[Room] = []
    fixed: list[Fixed] = []
    dimensions: list[Dimension] = []


ROOM_LABELS: dict[str, str] = {
    "hallway": "Прихожая",
    "corridor": "Коридор",
    "kitchen": "Кухня",
    "kitchen_living": "Кухня-гостиная",
    "living": "Гостиная",
    "bedroom": "Спальня",
    "kids": "Детская",
    "office": "Кабинет",
    "wardrobe": "Гардеробная",
    "storage": "Кладовая",
    "bathroom": "Ванная",
    "toilet": "Туалет",
    "bathroom_combined": "Санузел",
    "laundry": "Постирочная",
    "balcony": "Балкон",
    "loggia": "Лоджия",
    "other": "Помещение",
}
