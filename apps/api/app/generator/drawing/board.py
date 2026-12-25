"""Доска для подписей (D-085): что уже стоит на чертеже и где подписи лучше встать.

Знаки, стены и оборудование подпись закрывать не должны, на линии ей лучше не ложиться. Каждой
подписи дают варианты мест от лучшего к худшему, доска берёт место с наименьшим штрафом.
Все штрафы считаются в мм на бумаге, поэтому от масштаба не зависят.
"""

from collections.abc import Callable, Iterable, Sequence

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from app.generator.drawing.layout import text_box
from app.generator.drawing.pdf import HALO
from app.generator.drawing.primitives import Circle, Item, Line, Path, Poly, Text

TOLERANCE = 0.3  # мм² на листе: касание краем не считается наложением
BITE = 0.1  # мм²: столько знака может закрыть белая подложка подписи
COVERED = 100.0  # подпись легла на знак, стену или другую подпись
ORDER = 0.4  # следующий по порядку вариант чуть хуже предыдущего
PAD = 0.4  # мм: ближе подписи читаются слитно


def solid(it: Item) -> BaseGeometry | None:
    """Место, которое занимает знак целиком (у линии и подписи его нет)."""
    if isinstance(it, Circle):
        return Point(it.center).buffer(it.r)
    if isinstance(it, Path):
        shell = Polygon(it.rings[0], it.rings[1:]) if len(it.rings[0]) > 2 else None
        return shell.buffer(0) if shell is not None else None
    if isinstance(it, Poly) and it.closed and len(it.points) > 2:
        return Polygon(it.points).buffer(0)
    return None


def stroke(it: Item) -> BaseGeometry | None:
    """Линия, которой нарисован элемент."""
    if isinstance(it, Line):
        return LineString([it.a, it.b]) if it.a != it.b else None
    if isinstance(it, Poly):
        pts = [*it.points, it.points[0]] if it.closed else it.points
        return LineString(pts) if len(pts) > 1 else None
    shape = solid(it)
    return shape.boundary if shape is not None else None


class Board:
    def __init__(self, scale: int) -> None:
        self.scale = scale
        self.hard: list[BaseGeometry] = []
        self.lines: list[tuple[BaseGeometry, float]] = []
        self.texts: list[Text] = []
        self._boxes: list[Polygon] = []
        self._trees: tuple[int, int, STRtree, STRtree] | None = None

    def block(self, items: Iterable[Item | BaseGeometry]) -> None:
        """Знаки и стены: закрывать нельзя."""
        for it in items:
            g = it if isinstance(it, BaseGeometry) else solid(it)
            if g is not None and not g.is_empty:
                self.hard.append(g)

    def cross(self, items: Iterable[Item], weight: float = 1.0) -> None:
        """Линии: пересекать можно, но нежелательно."""
        for it in items:
            g = None if isinstance(it, Text) else stroke(it)
            if g is not None:
                self.lines.append((g, weight))

    def hold(self, texts: Iterable[Text]) -> None:
        for t in texts:
            self.texts.append(t)
            self._boxes.append(text_box(t, self.scale))

    def _index(self) -> tuple[STRtree, STRtree]:
        n, k = len(self.hard), len(self.lines)
        if self._trees is None or self._trees[:2] != (n, k):
            self._trees = (n, k, STRtree(self.hard), STRtree([g for g, _ in self.lines]))
        return self._trees[2], self._trees[3]

    def _over(self, t: Text, box: Polygon) -> tuple[Polygon, float]:
        """Что подпись закрывает (с подложкой, если она есть) и сколько из этого допустимо."""
        k = self.scale
        if not t.halo:
            return box, TOLERANCE * k * k
        return box.buffer(HALO * k, join_style="mitre"), BITE * k * k

    def cost(self, t: Text, inside: BaseGeometry | None = None) -> float:
        k = self.scale
        box = text_box(t, k)
        hard, lines = self._index()
        out = 0.0
        over, bite = self._over(t, box)
        for i in hard.query(over, predicate="intersects"):
            area = over.intersection(self.hard[int(i)]).area
            if area > bite:
                out += COVERED + 10 * area / k / k
        wide = box.buffer(PAD * k, join_style="mitre")
        for other in self._boxes:
            if wide.intersects(other):
                out += COVERED + 10 * wide.intersection(other).area / k / k
        if inside is not None and not inside.contains(box):
            out += COVERED / 2 + 5 * box.difference(inside).area / k / k
        for i in lines.query(box, predicate="intersects"):
            g, weight = self.lines[int(i)]
            out += weight * (0.5 + box.intersection(g).length / k)
        return out

    def best(
        self,
        cands: Sequence[Text],
        inside: BaseGeometry | None = None,
        extra: Callable[[int], float] = lambda i: ORDER * i,
    ) -> int:
        """Номер лучшего варианта; extra: своя цена каждого места."""
        found, low = 0, float("inf")
        for i, t in enumerate(cands):
            add = extra(i)
            if add >= low:
                continue
            c = add + self.cost(t, inside)
            if c < low:
                found, low = i, c
        return found

    def put(self, cands: Sequence[Text], inside: BaseGeometry | None = None) -> Text:
        t = cands[self.best(cands, inside)]
        self.hold([t])
        return t

    def bitten(self) -> list[str]:
        """Подписи, у которых белая подложка стёрла кусок знака или стены."""
        hard, _ = self._index()
        out = []
        for t, b in zip(self.texts, self._boxes, strict=True):
            over, bite = self._over(t, b)
            hits = hard.query(over, predicate="intersects")
            if t.halo and any(over.intersection(self.hard[int(j)]).area > bite for j in hits):
                out.append(t.text)
        return out

    def problems(self) -> list[str]:
        """Что всё-таки наложилось: для отчёта и тестов."""
        lim = TOLERANCE * self.scale**2
        hard, _ = self._index()
        out = []
        for i, (t, b) in enumerate(zip(self.texts, self._boxes, strict=True)):
            for j in hard.query(b, predicate="intersects"):
                if b.intersection(self.hard[int(j)]).area > lim:
                    out.append(f"подпись «{t.text}» закрывает знак или стену")
                    break
            for u, c in zip(self.texts[i + 1 :], self._boxes[i + 1 :], strict=True):
                if b.intersects(c) and b.intersection(c).area > lim:
                    out.append(f"подписи «{t.text}» и «{u.text}» налезают друг на друга")
        return out
