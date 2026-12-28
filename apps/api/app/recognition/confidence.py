"""Шаг confidence: оценка черновика и список мест для проверки (SPEC 6.5, план R1 задача 5).

Уверенность это минимум из четырёх величин:
- доля стен с уверенностью больше 0,8 (стен нет или нет ни одного помещения: 0);
- уверенность масштаба;
- 1 − |площадь − экспликация| / экспликация (без экспликации 1);
- 0, если валидатор нашёл ошибки, иначе 1.
Если косых рёбер заливки стен больше OBLIQUE_TOL (косые и кривые стены, задача 5
плана R1.1), уверенность не выше OBLIQUE_CAP и 1 − 2·доля, issue `oblique_walls`.
"""

from app.domain.apartment.geometry import total_area_m2
from app.domain.apartment.model import ApartmentModel
from app.domain.apartment.validate import has_errors, validate
from app.recognition.scale import Scale

WALL_OK = 0.8
AREA_TOL = 0.03
OPENING_OK = 0.6
OBLIQUE_TOL = 0.05  # доля косых рёбер заливки (oblique_share) больше: косые или кривые стены
OBLIQUE_CAP = 0.5  # план с такими стенами всегда смотрит оператор


def _issue(code: str, text: str, element_id: str | None = None) -> dict:
    return {"code": code, "element_id": element_id, "text": text}


SCALE_UNKNOWN = _issue("scale_unknown", "Не нашли масштаб: на плане нет размеров и подписи «1:N».")
# ограждение балкона по цветной штриховке (D-079): признак выведен по одному листу
PARAPET_CAP = 0.5
PARAPET_FOUND = _issue(
    "parapet_found", "Ограждение балкона нашли по цветной штриховке. Проверьте его на плане."
)
NOT_A_PLAN = _issue(
    "not_a_plan",
    "На картинке не нашли план: снимок слишком тёмный или это не план. Его посмотрит инженер.",
)
TOO_COMPLEX = _issue(
    "too_complex",
    "План слишком сложный для автоматического распознавания. Его посмотрит инженер.",
)
SCALE_GUESS = _issue(
    "scale_guess",
    "Масштаб на картинке не найден, задан примерно. Введите длину одной стены, план "
    "пересчитается целиком.",
)
SCALE_AREA = _issue(
    "scale_area",
    "Размеры рассчитали по площади квартиры. Знаете длину стены? Введите её, план станет точнее.",
)
SCALE_DISAGREE = _issue(
    "scale_disagree", "Размеры на плане не сходятся с подписью масштаба. Проверьте масштаб."
)


def score(
    model: ApartmentModel,
    scale: Scale,
    declared_m2: float | None,
    oblique: float = 0.0,
    oblique_gaps: bool = False,
) -> tuple[float, list[dict]]:
    issues: list[dict] = []
    if scale.source == "none":
        issues.append(dict(SCALE_UNKNOWN))
    if scale.source == "guess":
        issues.append(dict(SCALE_GUESS))
    if scale.source == "area":
        issues.append(dict(SCALE_AREA))
    if scale.disagree:
        issues.append(dict(SCALE_DISAGREE))
    if oblique_gaps:
        issues.append(
            _issue(
                "oblique_openings_skipped",
                "На косой стене есть окно или проём, мы его не распознали. Добавьте его вручную.",
            )
        )
    walls = model.walls
    share = (
        sum((w.confidence or 0) > WALL_OK for w in walls) / len(walls)
        if walls and model.rooms
        else 0.0
    )
    if share < WALL_OK:
        issues.append(
            _issue(
                "low_wall_confidence",
                "Не все стены распознались уверенно, проверьте контур квартиры.",
            )
        )
    area_f = 1.0
    if declared_m2:
        area = total_area_m2(model)
        diff = abs(area - declared_m2) / declared_m2
        area_f = max(0.0, 1 - diff)
        if diff > AREA_TOL:
            issues.append(
                _issue(
                    "area_mismatch",
                    f"Площадь по плану {area:.1f} м², а в экспликации {declared_m2:.1f} м². "
                    "Проверьте размеры комнат.",
                )
            )
    for o in model.openings:
        if (o.confidence or 0) < OPENING_OK:
            issues.append(
                _issue("opening_unsure", "Проверьте этот проём: дверь, окно или арка.", o.id)
            )
    problems = validate(model)
    for p in problems:
        if p.level == "error":
            issues.append(_issue("validation", p.message, p.element_id))
    valid_f = 0.0 if has_errors(problems) else 1.0
    conf = min(share, scale.confidence, area_f, valid_f)
    if oblique > OBLIQUE_TOL:
        # ниже порога (0-1.4% на прямых обмерах) не трогаем: косые торцы и фаски бывают везде
        conf = min(conf, OBLIQUE_CAP, max(0.0, 1 - 2 * oblique))
        issues.append(
            _issue(
                "oblique_walls",
                "На плане есть косые или кривые стены, они распознаны неточно. "
                "Проверьте контур квартиры.",
            )
        )
    return round(conf, 3), issues
