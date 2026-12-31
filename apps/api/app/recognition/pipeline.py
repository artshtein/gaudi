"""Распознавание векторного PDF обмера целиком (SPEC 6.2, план R1 задача 5) и растра
(план R2.0, docs/plans/2026-12-17-recognition-r2-0.md).

`recognize_pdf` и `recognize_image` не бросают исключений: любая ошибка превращается
в результат с уверенностью 0 и issue `error`, задача тогда уходит оператору.
"""

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypeGuard

from shapely.geometry import Polygon

from app.core.config import get_settings
from app.domain.apartment.model import ApartmentModel
from app.recognition.assemble import assemble
from app.recognition.budget import Overtime, check, limit
from app.recognition.confidence import (
    NOT_A_PLAN,
    PARAPET_CAP,
    PARAPET_FOUND,
    SCALE_UNKNOWN,
    TOO_COMPLEX,
    score,
)
from app.recognition.explication import FROM_TABLE, name_rooms, table_rows
from app.recognition.extract import extract
from app.recognition.hatch import hatch_outline
from app.recognition.oblique import OBLIQUE_GAP_CONF, drop_staircase, oblique_walls
from app.recognition.openings import detect_openings
from app.recognition.parapet import detect_parapets, rooms_without
from app.recognition.raster import NotAPlan, load, straighten, to_prims
from app.recognition.rooms import declared_area, label_rooms
from app.recognition.scale import Scale, area_scale, find_scale, guess_scale
from app.recognition.types import Prims
from app.recognition.walls import (
    detect_walls,
    glazing_points,
    oblique_share,
    slanted_glazing,
    wall_polys,
)

log = logging.getLogger(__name__)
RASTER_BUDGET_S = 45.0  # срок на картинку: план набора 8-14 с, запас на загруженную машину
# растр всегда идёт к оператору (D-074 п. 3): уверенность ниже recog_operator_threshold (0,6)
RASTER_MAX_CONF = 0.5
# масштаб угадан, помещений нет, а стены разбросаны шире: это крошки на фото, а не квартира
MAX_SPAN_MM = 40_000
ALL_ROOMS = (0.93, 1.25)  # сумма помещений к площади из договора: все найдены
NEAR_SCALES = (0.99, 1.01)  # помещений не хватило: пробуем масштаб чуть в стороне
OnStep = Callable[[str], None]  # имя законченного шага: сервис показывает этап клиенту


@dataclass
class Result:
    model: ApartmentModel | None
    confidence: float
    issues: list[dict]
    timings: dict[str, int] = field(default_factory=dict)
    underlay_frame: tuple[int, int, int] | None = None
    # растр: на сколько градусов повёрнута картинка перед распознаванием; подложку надо
    # повернуть так же (`raster.rotate`), иначе стены с ней разойдутся
    deskew_deg: float = 0.0


def _error(e: Exception, timings: dict[str, int]) -> Result:
    log.exception("recognition failed")
    return Result(
        None,
        0.0,
        [
            {
                "code": "error",
                "element_id": None,
                "text": f"Не получилось распознать план: {type(e).__name__}",
            }
        ],
        timings,
    )


class _Clock:
    def __init__(self, on_step: OnStep | None = None) -> None:
        self.timings: dict[str, int] = {}
        self.on_step = on_step
        self.t0 = time.perf_counter()

    def tick(self, step: str) -> None:
        check()
        now = time.perf_counter()
        self.timings[step] = round((now - self.t0) * 1000)
        if self.on_step:
            self.on_step(step)
        self.t0 = time.perf_counter()


def recognize_pdf(pdf: bytes, page: int, on_step: OnStep | None = None) -> Result:
    clock = _Clock(on_step)
    try:
        prims = extract(pdf, page)
        clock.tick("extract")
        scale = find_scale(prims)
        clock.tick("scale")
        if scale.source == "none":
            return Result(None, 0.0, [dict(SCALE_UNKNOWN)], clock.timings)
        return _recognize(prims, scale, clock)
    except Exception as e:  # распознавание не должно ронять воркер
        return _error(e, clock.timings)


def recognize_image(
    data: bytes,
    mm_per_px: float | None = None,
    budget_s: float | None = None,
    on_step: OnStep | None = None,
    area_m2: float | None = None,
) -> Result:
    """Растр: `mm_per_px` известен (прогон набора, масштаб от оператора), считается по площади
    квартиры вместе с балконом `area_m2` от клиента (`area_scale`) или берётся заглушка
    `guess_scale` с issue `scale_guess` и низкой уверенностью. `budget_s` больше боевого только у прогона набора: качество не должно зависеть от скорости
    машины CI."""
    clock = _Clock(on_step)
    try:
        if budget_s is None:
            # медленная машина (демо-стенд, D-077) задаёт свой срок настройкой
            budget_s = get_settings().recognition_raster_budget_s or RASTER_BUDGET_S
        with limit(budget_s):
            return _image(data, mm_per_px, clock, area_m2)
    except Overtime:
        log.warning("raster recognition over budget: %s", clock.timings)
        return Result(None, 0.0, [dict(TOO_COMPLEX)], clock.timings)
    except Exception as e:  # распознавание не должно ронять воркер
        return _error(e, clock.timings)


def _span_mm(m: ApartmentModel) -> int:
    xs = [p.x for w in m.walls for p in (w.start, w.end)]
    ys = [p.y for w in m.walls for p in (w.start, w.end)]
    return max(max(xs) - min(xs), max(ys) - min(ys)) if xs else 0


def _rooms_m2(m: ApartmentModel | None) -> float:
    return sum(Polygon([(p.x, p.y) for p in r.polygon]).area for r in m.rooms) / 1e6 if m else 0.0


def _rooms_n(r: Result) -> int:
    return len(r.model.rooms) if r.model else 0


def _by_area(prims: Prims, scale: Scale, clock: _Clock, area_m2: float, r: Result) -> Result:
    """Площадь от клиента проверяет сборку: сумма помещений меньше неё, значит помещение не
    замкнулось. Часто виноват порог, до которого стене не хватило миллиметра, и при масштабе
    на процент в сторону план собирается (raster-10, D-116). Берём вариант, где помещений
    хватило, а поправку масштаба только если она их не теряет."""

    def run(mm: float) -> Result | None:
        try:
            return _recognize(prims, Scale(mm, "area", scale.confidence), clock, mm)
        except Overtime:  # срок вышел на повторе: отдаём то, что уже нашли
            return None

    def full(x: Result | None) -> TypeGuard[Result]:
        return x is not None and ALL_ROOMS[0] <= _rooms_m2(x.model) / area_m2 <= ALL_ROOMS[1]

    mm = scale.mm_per_pt
    if not full(r):
        for k in NEAR_SCALES:
            if full(x := run(mm * k)):
                r, mm = x, mm * k
                break
        else:
            return r
    # сумма помещений точнее контура стен: он чуть врёт на углах и окнах
    k = math.sqrt(area_m2 / _rooms_m2(r.model))
    if abs(k - 1) > 0.005 and full(x := run(mm * k)) and _rooms_n(x) >= _rooms_n(r):
        return x
    return r


def _image(
    data: bytes, mm_per_px: float | None, clock: _Clock, area_m2: float | None = None
) -> Result:
    img, k = load(data)
    img, deg = straighten(img)
    # масштаб задан для исходных пикселей, картинка могла уменьшиться в k раз
    given = mm_per_px * k if mm_per_px else None
    try:
        prims = to_prims(img, given)
    except NotAPlan:
        return Result(None, 0.0, [dict(NOT_A_PLAN)], clock.timings)
    clock.tick("raster")
    # без масштаба зоны пола не отсеиваются (hatch_mask), заглушка видит их как стены
    if given:
        scale = Scale(given, "given", 1.0)
    else:
        scale = area_scale(prims, area_m2) if area_m2 else guess_scale(prims)
        if scale.source == "area":  # с настоящим масштабом зоны пола и штриховка отсеиваются
            prims = to_prims(img, scale.mm_per_pt)
    clock.tick("scale")
    if scale.source == "none":
        # ни одной стены: это не план, про масштаб спрашивать нечего
        issue = SCALE_UNKNOWN if prims.polys else NOT_A_PLAN
        return Result(None, 0.0, [dict(issue)], clock.timings)
    r = _recognize(prims, scale, clock, scale.mm_per_pt)
    if area_m2 and scale.source == "area":
        r = _by_area(prims, scale, clock, area_m2, r)
    if r.model and not r.model.walls:
        # пятна в маске есть, а стен из них не вышло: пустая квартира никому не нужна
        return Result(None, 0.0, [dict(NOT_A_PLAN)], clock.timings)
    if (
        scale.source == "guess"
        and r.model
        and not r.model.rooms
        and _span_mm(r.model) > MAX_SPAN_MM
    ):
        return Result(None, 0.0, [dict(NOT_A_PLAN)], clock.timings)
    r.confidence = min(r.confidence, RASTER_MAX_CONF)
    r.deskew_deg = deg
    return r


def _recognize(prims: Prims, scale: Scale, clock: _Clock, px_mm: float = 0.0) -> Result:
    """`px_mm`: мм на пиксель у растра (край стен ступенчатый), 0 у вектора."""
    tick = clock.tick
    timings = clock.timings
    walls = detect_walls(prims, scale)
    tick("walls")
    fills = wall_polys(prims, scale)
    slanted = oblique_walls(fills, walls, px_mm)
    walls = drop_staircase(walls, slanted, fills)
    walls += slanted_glazing(prims, scale, walls, slanted)
    parapets = detect_parapets(prims, scale, walls)
    if parapets:  # внутри помещений так рисуют новые перегородки и обшивку
        inner = rooms_without(walls, detect_openings(prims, walls, scale), slanted)
        parapets = detect_parapets(prims, scale, walls, inner)
    walls += parapets
    oblique = oblique_share(fills, walls + slanted, hatch_outline(prims, scale), px_mm)
    skipped = any(o.confidence == OBLIQUE_GAP_CONF for o in slanted)
    tick("oblique")
    openings = detect_openings(prims, walls, scale)
    tick("openings")
    model, shift = assemble(walls, openings, slanted)
    tick("assemble")
    model = label_rooms(model, prims, scale, shift, glazing_points(walls))
    declared = declared_area(prims)
    model.meta.declared_area_m2 = declared
    named = name_rooms(model, table_rows(prims))
    tick("rooms")
    conf, issues = score(model, scale, declared, oblique, skipped)
    if named:
        issues.append(dict(FROM_TABLE))
    if parapets:
        conf = min(conf, PARAPET_CAP)
        issues.append(dict(PARAPET_FOUND))
    tick("confidence")
    frame = (max(1, round(prims.page_w * scale.mm_per_pt)), -shift[0], -shift[1])
    return Result(model, conf, issues, timings, frame)
