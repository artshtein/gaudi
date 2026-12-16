"""Распознавание векторного PDF обмера целиком (SPEC 6.2, план R1 задача 5).

`recognize_pdf` не бросает исключений: любая ошибка превращается в результат
с уверенностью 0 и issue `error`, задача тогда уходит оператору.
"""

import logging
import time
from dataclasses import dataclass, field

from app.domain.apartment.model import ApartmentModel
from app.recognition.assemble import assemble
from app.recognition.confidence import SCALE_UNKNOWN, score
from app.recognition.extract import extract
from app.recognition.hatch import hatch_outline
from app.recognition.oblique import OBLIQUE_GAP_CONF, drop_staircase, oblique_walls
from app.recognition.openings import detect_openings
from app.recognition.rooms import declared_area, label_rooms
from app.recognition.scale import find_scale
from app.recognition.walls import detect_walls, glazing_points, oblique_share, wall_polys

log = logging.getLogger(__name__)


@dataclass
class Result:
    model: ApartmentModel | None
    confidence: float
    issues: list[dict]
    timings: dict[str, int] = field(default_factory=dict)
    underlay_frame: tuple[int, int, int] | None = None


def recognize_pdf(pdf: bytes, page: int) -> Result:
    timings: dict[str, int] = {}
    t0 = time.perf_counter()

    def tick(step: str) -> None:
        nonlocal t0
        now = time.perf_counter()
        timings[step] = round((now - t0) * 1000)
        t0 = now

    try:
        prims = extract(pdf, page)
        tick("extract")
        scale = find_scale(prims)
        tick("scale")
        if scale.source == "none":
            return Result(None, 0.0, [dict(SCALE_UNKNOWN)], timings)
        walls = detect_walls(prims, scale)
        tick("walls")
        fills = wall_polys(prims, scale)
        slanted = oblique_walls(fills, walls)
        walls = drop_staircase(walls, slanted, fills)
        oblique = oblique_share(fills, walls + slanted, hatch_outline(prims, scale))
        skipped = any(o.confidence == OBLIQUE_GAP_CONF for o in slanted)
        tick("oblique")
        openings = detect_openings(prims, walls, scale)
        tick("openings")
        model, shift = assemble(walls, openings, slanted)
        tick("assemble")
        model = label_rooms(model, prims, scale, shift, glazing_points(walls))
        declared = declared_area(prims)
        model.meta.declared_area_m2 = declared
        tick("rooms")
        conf, issues = score(model, scale, declared, oblique, skipped)
        tick("confidence")
        frame = (max(1, round(prims.page_w * scale.mm_per_pt)), -shift[0], -shift[1])
        return Result(model, conf, issues, timings, frame)
    except Exception as e:  # распознавание не должно ронять воркер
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
