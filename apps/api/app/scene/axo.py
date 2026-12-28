"""Аксонометрия 3D-сцены для листа PDF (план docs/plans/2026-12-16-viewer3d-2.md, задача 2).

Изометрия: зритель на бесконечности в направлении угла (±1, 1, ±1), бумага в мм до масштаба,
y бумаги вверх. Грани, обращённые от зрителя, отбрасываются. Порядок рисования не по глубине
центра (длинная стена и тумба у её конца так ломаются), а топологический: для пары коробок,
перекрывающихся на бумаге, ищется разделяющая плоскость. У коробок сцены поворот только
вокруг вертикали, поэтому непересекающиеся коробки разделяет либо горизонталь (одна выше
другой), либо вертикальная плоскость по ребру основания одной из них. Ближе к зрителю та,
что по его сторону плоскости. Пересекающиеся коробки (мебель, заходящая в стену) и циклы
решает глубина центра. У стен куски боковых граней внутри соседних стен не рисуются: в узле
коробки проникают друг в друга, и при любом порядке такой кусок лёг бы поверх видимой грани
соседки (ревью). Пол лежит на нуле под всем и рисуется первым."""

import heapq
import math
from dataclasses import dataclass
from typing import Literal

from shapely.affinity import translate
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.scene.model import Box, Scene

Corner = Literal["ne", "nw", "se", "sw"]
Vec = tuple[float, float, float]
Hide = tuple[BaseGeometry, BaseGeometry]  # основания соседних стен целиком и сжатые

CUT_KINDS = ("wall", "partition", "fixed", "finish")  # срезаются по высоте wall_cut
WALL_KINDS = ("wall", "partition")  # стыкуются в узлах, грани внутри соседей не рисуются
EPS_MM = 0.5  # касание коробок не перекрытие
HIDE_IN_MM = 1.0  # грань прячется, только если лежит внутри соседки глубже этого
PROBE_OUT_MM = 2.0  # проба за гранью: соседка вплотную по нормали закрывает торец
SIDE_LIGHT = 0.82  # боковая грань справа от зрителя
SIDE_DARK = 0.64  # боковая грань слева


@dataclass(frozen=True)
class Face:
    points: list[tuple[float, float]]  # мм бумаги, y вверх
    kind: str  # вид коробки или "floor"
    ref: str  # ref коробки или тип помещения
    shade: float  # 1.0 верх, меньше боковые
    depth: float  # глубина центра коробки к зрителю, больше ближе
    color: str | None = None  # цвет из проекта (Box.color, FloorPoly.color)


def _norm(v: Vec) -> Vec:
    n = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return v[0] / n, v[1] / n, v[2] / n


def _cross(a: Vec, b: Vec) -> Vec:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def view(corner: Corner) -> tuple[Vec, Vec, Vec]:
    """(к зрителю, вправо по бумаге, вверх по бумаге). n это −z (верх листа плана), e это +x.
    Правая тройка (вправо × вверх = к зрителю), поэтому картинка не зеркальная."""
    sz = -1.0 if corner[0] == "n" else 1.0
    sx = 1.0 if corner[1] == "e" else -1.0
    d = _norm((sx, 1.0, sz))
    r = _norm(_cross((0.0, 1.0, 0.0), d))
    return d, r, _cross(d, r)


@dataclass
class _Prism:
    box: Box
    base: list[tuple[float, float]]  # углы основания (x, z) по обходу
    y0: float
    y1: float
    axes: list[tuple[float, float]]  # нормали рёбер основания


def _prism(b: Box, y1: float) -> _Prism:
    a = math.radians(b.yaw / 100)
    ux, uz = math.cos(a), math.sin(a)
    vx, vz = -uz, ux
    hw, hd = b.w / 2, b.d / 2
    base = [
        (b.x + sx * hw * ux + sd * hd * vx, b.z + sx * hw * uz + sd * hd * vz)
        for sx, sd in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    return _Prism(b, base, float(b.y0), y1, [(ux, uz), (vx, vz)])


def _cut(boxes: list[Box], wall_cut: int) -> list[_Prism]:
    out = []
    for b in boxes:
        top = float(b.y0 + b.h)
        if b.kind in CUT_KINDS:
            if b.y0 >= wall_cut:
                continue
            top = min(top, float(wall_cut))
        out.append(_prism(b, top))
    return out


def _faces(
    p: _Prism,
    d: Vec,
    r: Vec,
    u: Vec,
    hide: "Hide | None" = None,
    stack: list[_Prism] | None = None,
) -> list[Face]:
    """Видимые грани призмы. `hide`: основания соседних стен не ниже этой, куски боковых
    граней внутри них не рисуются (стык стен в узле). `stack`: соседние панели отделки;
    боковая грань панели рисуется только по высоте, где к ней не прижата соседняя полоса
    (иначе закрытый торец просвечивал швом между полосами одной стены)."""

    def proj(x: float, y: float, z: float) -> tuple[float, float]:
        return x * r[0] + y * r[1] + z * r[2], x * u[0] + y * u[1] + z * u[2]

    cx = sum(q[0] for q in p.base) / 4
    cz = sum(q[1] for q in p.base) / 4
    depth = _dot((cx, (p.y0 + p.y1) / 2, cz), d)
    b = p.box
    out = []
    n = len(p.base)
    for i in range(n):
        (x0, z0), (x1, z1) = p.base[i], p.base[(i + 1) % n]
        nx, nz = z1 - z0, -(x1 - x0)  # нормаль ребра, наружу от центра основания
        if nx * ((x0 + x1) / 2 - cx) + nz * ((z0 + z1) / 2 - cz) < 0:
            nx, nz = -nx, -nz
        if nx * d[0] + nz * d[2] <= 1e-9:
            continue
        shade = SIDE_LIGHT if nx * r[0] + nz * r[2] > 0 else SIDE_DARK
        nn = math.hypot(nx, nz)
        unit = (nx / nn, nz / nn)
        spans = [(p.y0, p.y1)]
        if stack:
            m = Point(
                (x0 + x1) / 2 + unit[0] * PROBE_OUT_MM, (z0 + z1) / 2 + unit[1] * PROBE_OUT_MM
            )
            for q in stack:
                if Polygon(q.base).contains(m):
                    spans = _minus(spans, q.y0, q.y1)
        for (ax, az), (bx, bz) in _visible(((x0, z0), (x1, z1)), hide, unit):
            for y0, y1 in spans:
                pts = [proj(ax, y0, az), proj(bx, y0, bz), proj(bx, y1, bz), proj(ax, y1, az)]
                out.append(Face(pts, b.kind, b.ref, shade, depth, b.color))
    top = [proj(x, p.y1, z) for x, z in p.base]
    out.append(Face(top, b.kind, b.ref, 1.0, depth, b.color))
    return out


def _minus(spans: list[tuple[float, float]], a: float, b: float) -> list[tuple[float, float]]:
    """Интервалы высоты минус [a, b], куски короче EPS_MM отбрасываются."""
    out = []
    for y0, y1 in spans:
        for lo, hi in ((y0, min(y1, a)), (max(y0, b), y1)):
            if hi - lo >= EPS_MM:
                out.append((lo, hi))
    return out


def _visible(
    edge: tuple[tuple[float, float], tuple[float, float]],
    hide: Hide | None,
    normal: tuple[float, float] = (0.0, 0.0),
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Куски нижнего ребра боковой грани вне соседних стен, короче EPS_MM отбрасываются.
    Внутри соседки (глубже HIDE_IN_MM) ребро не видно. На её границе видно, если смотрит
    наружу (наружные грани узла и стены в одной плоскости), и не видно там, где сразу за ним
    по нормали соседка: торец стены, упёртый в соседнюю. Такой торец закрыт гранью соседки,
    но при растеризации его тёмный край просвечивал волоском на стыке. Прячется только та
    часть, за которой соседка, а не кусок целиком по пробе в середине: перегородка от грани
    стены иначе гасила всю грань стены (ревью)."""
    if hide is None:
        return [edge]
    full, inner = hide
    line = LineString(edge)
    if not full.intersects(line):
        return [edge]
    back = translate(full, -normal[0] * PROBE_OUT_MM, -normal[1] * PROBE_OUT_MM)
    rest = line.difference(inner).difference(back)
    out = []
    for g in getattr(rest, "geoms", [rest]):
        if isinstance(g, LineString) and g.length >= EPS_MM:
            c = list(g.coords)
            out.append(((c[0][0], c[0][1]), (c[-1][0], c[-1][1])))
    return out


def _hiders(prisms: list[_Prism]) -> "list[Hide | None]":
    """Для стен и перегородок: объединение оснований других стен и перегородок, которые
    перекрывают её по высоте целиком (низ не выше, верх не ниже). Сжато на HIDE_IN_MM:
    грань на границе соседки (наружные грани узла и стены в одной плоскости) видна, иначе
    они вычитали бы друг друга и в углу была бы дыра."""
    walls = [i for i, p in enumerate(prisms) if p.box.kind in WALL_KINDS]
    polys = {i: Polygon(prisms[i].base) for i in walls}
    out: list[Hide | None] = [None] * len(prisms)
    for i in walls:
        pi, gi = prisms[i], polys[i]
        near = [
            polys[j]
            for j in walls
            if j != i
            and prisms[j].y0 <= pi.y0 + EPS_MM
            and prisms[j].y1 >= pi.y1 - EPS_MM
            and polys[j].intersects(gi)
        ]
        if near:
            u = unary_union(near)
            out[i] = (u, u.buffer(-HIDE_IN_MM))
    return out


def _stack(p: _Prism, prisms: list[_Prism]) -> list[_Prism] | None:
    """Соседние панели отделки той же стены (основания касаются)."""
    if p.box.kind != "finish":
        return None
    g = Polygon(p.base).buffer(PROBE_OUT_MM)
    return [
        q for q in prisms if q is not p and q.box.kind == "finish" and g.intersects(Polygon(q.base))
    ]


def _span(pts: list[tuple[float, float]], ax: tuple[float, float]) -> tuple[float, float]:
    vs = [x * ax[0] + z * ax[1] for x, z in pts]
    return min(vs), max(vs)


def _front(a: _Prism, b: _Prism, d: Vec) -> int:
    """1: b ближе к зрителю, −1: a ближе, 0: разделяющей плоскости нет (пересекаются)."""
    if a.y1 <= b.y0 + EPS_MM:
        return 1  # b выше, зритель сверху
    if b.y1 <= a.y0 + EPS_MM:
        return -1
    for ax in a.axes + b.axes:
        toward = ax[0] * d[0] + ax[1] * d[2]
        if abs(toward) < 1e-9:
            continue  # плоскость смотрит ребром на зрителя, порядка не даёт
        lo_a, hi_a = _span(a.base, ax)
        lo_b, hi_b = _span(b.base, ax)
        if hi_a <= lo_b + EPS_MM:
            return 1 if toward > 0 else -1
        if hi_b <= lo_a + EPS_MM:
            return -1 if toward > 0 else 1
    return 0


def axo(scene: Scene, corner: Corner, wall_cut: int = 1500) -> list[Face]:
    """Грани от дальних к ближним: сначала пол, потом коробки в порядке перекрытия."""
    d, r, u = view(corner)
    floors = [
        Face(
            [(p.x * r[0] + p.y * r[2], p.x * u[0] + p.y * u[2]) for p in f.points],
            "floor",
            f.type,
            1.0,
            -math.inf,
            f.color,
        )
        for f in scene.floors
    ]
    prisms = _cut(scene.boxes, wall_cut)
    faces = [
        _faces(p, d, r, u, h, _stack(p, prisms))
        for p, h in zip(prisms, _hiders(prisms), strict=True)
    ]
    hulls = [Polygon([q for f in fs for q in f.points]).convex_hull for fs in faces]
    boxes = [h.bounds for h in hulls]
    depth = [fs[0].depth for fs in faces]
    n = len(prisms)
    after: list[list[int]] = [[] for _ in range(n)]  # i рисуется раньше всех after[i]
    indeg = [0] * n
    sure: list[set[int]] = [set() for _ in range(n)]  # кто точно дальше: есть плоскость
    for i in range(n):
        bi = boxes[i]
        for j in range(i + 1, n):
            bj = boxes[j]
            if bi[2] <= bj[0] or bj[2] <= bi[0] or bi[3] <= bj[1] or bj[3] <= bi[1]:
                continue
            if hulls[i].intersection(hulls[j]).area <= EPS_MM**2:
                continue
            plane = _front(prisms[i], prisms[j], d)
            f = plane or (1 if depth[j] >= depth[i] else -1)
            a, b = (i, j) if f > 0 else (j, i)
            after[a].append(b)
            indeg[b] += 1
            if plane:
                sure[b].add(a)
    # Кана: из готовых первой идёт дальняя. Цикл рвём там, где порядок взят по глубине центра
    # у пересекающихся коробок (стены в узле): иначе панель за стеной ложилась поверх неё
    ready = [(depth[i], i) for i in range(n) if indeg[i] == 0]
    heapq.heapify(ready)
    done = [False] * n
    order: list[int] = []
    while len(order) < n:
        if not ready:
            left = [i for i in range(n) if not done[i]]
            free = [i for i in left if all(done[a] for a in sure[i])]
            k = min(free or left, key=lambda i: depth[i])
            indeg[k] = 0
            ready.append((depth[k], k))
        _, i = heapq.heappop(ready)
        if done[i]:
            continue
        done[i] = True
        order.append(i)
        for j in after[i]:
            indeg[j] -= 1
            if indeg[j] == 0 and not done[j]:
                heapq.heappush(ready, (depth[j], j))
    return floors + [f for i in order for f in faces[i]]
