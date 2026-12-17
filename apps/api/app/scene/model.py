"""Схема 3D-сцены. Всё в целых мм: x и z по плану (z = y плана), y вверх, пол на y = 0."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.apartment.model import Point, RoomType

HEX = r"^#[0-9a-f]{6}$"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point3(_M):
    x: int
    y: int
    z: int


class Box(_M):
    """Прямоугольная коробка: центр основания (x, z), низ y0, длина w вдоль оси, толщина
    или глубина d, высота h, угол оси от +x к +z в сотых градуса. У мебели ось это w
    «вдоль стены» генератора (yaw = rotation·100), фасад смотрит по оси, повёрнутой на +90°:
    при rotation 0 в +z (+y плана), при 90 в −x."""

    kind: Literal["wall", "partition", "furniture", "fixed", "kitchen_upper", "finish"]
    ref: str = Field(
        description="id стены или перегородки, тип предмета для мебели и оборудования, тип "
        "нижнего модуля для верхнего шкафа, зона отделки (main, accent, backsplash, tile)"
    )
    x: int
    z: int
    y0: int = 0
    w: int = Field(gt=0)
    d: int = Field(gt=0)
    h: int = Field(gt=0)
    yaw: int = 0
    color: str | None = Field(
        default=None, pattern=HEX, description="цвет из проекта; нет: по виду коробки"
    )


class FloorPoly(_M):
    room_id: str
    type: RoomType
    points: list[Point]
    color: str | None = Field(
        default=None, pattern=HEX, description="тон покрытия пола; нет: по типу помещения"
    )


class Camera(_M):
    name: Literal["top", "entrance"]
    pos: Point3
    target: Point3


class Bounds(_M):
    x0: int
    z0: int
    x1: int
    z1: int


class Scene(_M):
    boxes: list[Box] = []
    floors: list[FloorPoly] = []
    cameras: list[Camera] = []
    bounds: Bounds
    ceiling_height: int
    design_version: int | None = None
