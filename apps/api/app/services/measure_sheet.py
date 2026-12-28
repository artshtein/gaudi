"""Обмерный план клиенту: один лист A3 по текущей модели квартиры (SPEC 5.4, P1).

Чертёж рисует тот же код, что лист 3 пакета заказа. Отличается штамп: номер проекта вместо
номера заказа и версия плана вместо концепции. Имени и адреса на листе нет (D-009).
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import quote

from fastapi import Response
from shapely.errors import ShapelyError

from app.core.errors import ApiError
from app.db.models import Apartment
from app.domain.apartment.geometry import recompute
from app.domain.apartment.model import ApartmentModel
from app.generator.context import PlanContext
from app.generator.drawing.pdf import SCALES
from app.generator.drawing.sheet import SheetMeta, new_document
from app.generator.pipeline import field_rect
from app.generator.sheets import measure

Kind = Literal["pdf", "png", "svg"]

PNG_DPI = 200
MOSCOW = timezone(timedelta(hours=3))
# полотно редактора до 50 м: на A3 такой план входит только мельче обычного ряда
CLIENT_SCALES = (*SCALES, 150, 200, 250)
MIME: dict[Kind, str] = {"pdf": "application/pdf", "png": "image/png", "svg": "image/svg+xml"}
_BINARY = {"schema": {"type": "string", "format": "binary"}}
PDF_RESPONSE: dict[str, Any] = {
    "description": "Обмерный план, PDF A3",
    "content": {MIME["pdf"]: _BINARY},
}
PNG_RESPONSE: dict[str, Any] = {
    "description": "Обмерный план, PNG",
    "content": {MIME["png"]: _BINARY},
}
SVG_RESPONSE: dict[str, Any] = {
    "description": "Обмерный план, SVG",
    "content": {MIME["svg"]: _BINARY},
}
# MuPDF не потокобезопасен, а синхронные эндпоинты FastAPI идут в пуле потоков
_LOCK = threading.Lock()


def build_sheet(
    model: ApartmentModel,
    *,
    code: str,
    version: int,
    confirmed: bool,
    date: str,
    kind: Kind = "pdf",
) -> bytes:
    ctx = PlanContext(model)
    with _LOCK:
        doc = new_document()
        try:
            scale = measure.scale_for(ctx, field_rect(), CLIENT_SCALES)
            state = "подтверждён" if confirmed else "черновик"
            meta = SheetMeta(
                number=1,
                total=1,
                title=measure.TITLE,
                scale=scale,
                project_code=code,
                concept=f"Версия {version}, {state}",
                date=date,
                concept_label="План",
            )
            measure.render(doc, ctx, meta)
            if kind == "png":
                png: bytes = doc[0].get_pixmap(dpi=PNG_DPI).tobytes("png")
                return png
            if kind == "svg":
                # подписи контурами: шрифта листа на компьютере клиента нет
                svg: str = doc[0].get_svg_image(text_as_path=True)
                return svg.encode()
            doc.subset_fonts()
            pdf: bytes = doc.tobytes(garbage=3, deflate=True)
            return pdf
        finally:
            doc.close()


def response(project_id: uuid.UUID, a: Apartment, kind: Kind) -> Response:
    model = recompute(ApartmentModel.model_validate(a.model))
    if not model.walls:
        raise ApiError(422, "plan_empty", "На плане пока нет стен. Нарисуйте их и скачайте план")
    try:
        body = build_sheet(
            model,
            code=project_id.hex[:8].upper(),
            version=a.version,
            confirmed=a.status == "confirmed",
            date=datetime.now(UTC).astimezone(MOSCOW).strftime("%d.%m.%Y"),
            kind=kind,
        )
    except ShapelyError as e:  # черновик с самопересечениями
        raise ApiError(
            422, "plan_invalid", "На плане есть ошибки, исправьте отмеченные места"
        ) from e
    name = quote(f"Обмерный план.{kind}")
    return Response(
        body,
        media_type=MIME[kind],
        headers={
            "Content-Disposition": f"attachment; filename=\"plan.{kind}\"; filename*=UTF-8''{name}",
            "Cache-Control": "private, no-store",
        },
    )
