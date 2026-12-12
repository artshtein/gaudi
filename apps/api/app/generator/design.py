"""DesignModel v1 (docs/GENERATOR.md 2.1): все решения проекта. Размеры и координаты: целые мм.

Площади (`area_m2`) пишет генератор для ведомостей и пересчитывает при правке, руками не задаются.
JSON Schema: packages/design-schema/design.schema.json (make gen).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.apartment.model import Point

SCHEMA_VERSION = "1.0"
GENERATOR_VERSION = "0.1.0"

Rotation = Literal[0, 90, 180, 270]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Size3(_M):
    w: int = Field(gt=0)
    d: int = Field(gt=0)
    h: int = Field(gt=0)


class Zone(_M):
    id: str
    room_id: str
    kind: Literal[
        "sleep",
        "living",
        "dining",
        "work",
        "kids_play",
        "storage",
        "kitchen_work",
        "entry",
        "bath",
        "laundry",
    ]
    polygon: list[Point] = Field(min_length=3)
    why: str = ""


class Partition(_M):
    id: str
    start: Point
    end: Point
    thickness: int = Field(gt=0)
    kind: Literal["gkl", "wardrobe"] = "gkl"


class Tiers(_M):
    budget: str = ""
    mid: str = ""
    premium: str = ""


class Furniture(_M):
    id: str
    type: str
    room_id: str
    zone_id: str | None = None
    position: Point = Field(description="левый верхний угол до поворота, мм")
    rotation: Rotation = 0
    size: Size3
    against_wall: str | None = None
    tiers: Tiers = Tiers()


class KitchenModule(_M):
    module: str
    w: int = Field(gt=0)
    wall: str
    offset: int = Field(ge=0)


class Kitchen(_M):
    layout: Literal["linear", "corner", "u", "parallel", "island"]
    run: list[KitchenModule] = []
    counter_h: int = 900
    upper_h: int = 720


SocketPurpose = Literal[
    "bedside", "desk", "tv", "kitchen_counter", "appliance", "general", "window", "router",
    "vacuum", "washer", "boiler", "ac", "lan", "tv_antenna", "mirror", "hood", "hair_dryer",
    "heater", "thermostat",
]  # fmt: skip


class Socket(_M):
    id: str
    room_id: str
    wall_id: str
    offset: int = Field(ge=0)
    h: int = Field(ge=0)
    count: int = Field(default=1, ge=1, le=4)
    ip: Literal["IP20", "IP44"] = "IP20"
    purpose: SocketPurpose = "general"
    group: str | None = None
    why: str = ""


class Switch(_M):
    id: str
    room_id: str
    wall_id: str
    offset: int = Field(ge=0)
    h: int = 900
    keys: int = Field(default=1, ge=1, le=2)
    kind: Literal["single", "pass", "cross", "master"] = "single"
    controls: list[str] = []


class Light(_M):
    id: str
    room_id: str
    kind: Literal["ceiling", "spot", "pendant", "track", "wall", "led_strip", "floor"]
    position: Point
    h: int | None = Field(
        default=None, ge=0, description="высота бра и подсветки; у потолочных None"
    )
    scenario: Literal["general", "work", "local", "evening"] = "general"
    cct_k: int = Field(default=3000, ge=2200, le=6500)
    group: str | None = None


class Group(_M):
    id: str
    kind: Literal["sockets", "light", "appliance"]
    title: str = ""
    rcd_ma: int | None = None


class Electric(_M):
    sockets: list[Socket] = []
    switches: list[Switch] = []
    lights: list[Light] = []
    groups: list[Group] = []


class Floor(_M):
    room_id: str
    material: str
    direction_deg: Literal[0, 90] = 0
    warm: bool = False
    threshold: str | None = None
    zone: Literal["room", "kitchen_work", "wet"] = "room"
    polygon: list[Point] = Field(default=[], description="пусто: всё помещение")
    area_m2: float = Field(default=0, ge=0)


class WarmFloor(_M):
    room_id: str
    polygon: list[Point]
    area_m2: float = Field(ge=0)
    thermostat_socket_id: str | None = None


class Ceiling(_M):
    room_id: str
    type: Literal["paint", "stretch", "gkl"]
    level_mm: int = Field(gt=0, description="отметка от чистого пола")
    cove: bool = False
    curtain_niche: bool = False
    area_m2: float = Field(default=0, ge=0)


class Skirting(_M):
    wall_id: str
    type: str
    h: int = Field(gt=0)
    room_id: str = ""
    length_mm: int = Field(default=0, ge=0)


class Color(_M):
    hex: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    code: str | None = None


class WallFinish(_M):
    room_id: str
    wall_id: str
    material: str
    color: Color | None = None
    area_m2: float = Field(ge=0, description="участок минус проёмы в нём")
    tile_h: int | None = None
    zone: Literal["main", "accent", "backsplash", "tile"] = "main"
    code: str = Field(default="", description="ОТ-n, один код на пару материал и цвет")
    a: int = Field(default=0, ge=0, description="начало участка вдоль стены помещения, мм")
    b: int = Field(default=0, ge=0, description="конец участка вдоль стены помещения, мм")
    h0: int = Field(default=0, ge=0, description="низ участка от чистого пола, мм")
    h1: int = Field(default=0, ge=0, description="верх участка от чистого пола, мм")


class Elevation(_M):
    id: str
    room_id: str
    wall_id: str
    side: Literal["N", "E", "S", "W"]
    number: str = Field(description="Р1, Р2…")
    sheet: str = Field(description="номер листа 23-28")
    scale: int = Field(gt=0)


class Outlet(_M):
    kind: Literal["cold", "hot", "sewer"]
    h: int = Field(ge=0, description="от чистого пола до оси, мм")
    d_mm: int = Field(default=20, gt=0)


class Plumbing(_M):
    id: str
    fixture: Literal[
        "sink", "toilet", "shower", "bath", "washer", "dishwasher", "kitchen_sink", "boiler",
        "bidet", "towel_rail",
    ]  # fmt: skip
    position: Point
    riser_id: str | None = None
    outlet_h: int = Field(ge=0, description="высота канализации или, без неё, воды")
    room_id: str = ""
    wall_id: str | None = None
    offset: int = Field(default=0, ge=0)
    outlets: list[Outlet] = []
    why: str = ""


class Note(_M):
    sheet: str
    text: str


class LlmUsage(_M):
    provider: str = "none"
    calls: int = 0
    tokens: int = 0


class GeneratorInfo(_M):
    version: str = GENERATOR_VERSION
    seed: int = 42
    llm: LlmUsage = LlmUsage()


class DesignModel(_M):
    schema_version: str = SCHEMA_VERSION
    order_id: str
    apartment_version: int
    profile_version: int
    concept_slug: str
    zones: list[Zone] = []
    partitions: list[Partition] = []
    furniture: list[Furniture] = []
    kitchen: Kitchen | None = None
    electric: Electric = Electric()
    floors: list[Floor] = []
    ceilings: list[Ceiling] = []
    skirting: list[Skirting] = []
    walls_finish: list[WallFinish] = []
    plumbing: list[Plumbing] = []
    warm_floors: list[WarmFloor] = []
    elevations: list[Elevation] = []
    notes: list[Note] = []
    site_checks: list[str] = []
    designer_todo: list[str] = []
    generator: GeneratorInfo = GeneratorInfo()


def empty_design(
    order_id: str, apartment_version: int, profile_version: int, concept_slug: str
) -> DesignModel:
    return DesignModel(
        order_id=order_id,
        apartment_version=apartment_version,
        profile_version=profile_version,
        concept_slug=concept_slug,
    )
