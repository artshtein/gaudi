import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

from app.domain.brief.notes import MAX_ITEMS, MAX_LENGTH

City = Literal["moscow", "spb", "other"]


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


# auth
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    consent_version: str

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not re.search(r"[A-Za-zА-Яа-яЁё]", v) or not re.search(r"\d", v):
            raise ValueError("Пароль должен содержать хотя бы одну букву и одну цифру")
        return v

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Введите имя")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    name: str
    role: str


class ConsentOut(BaseModel):
    kind: str
    version: str
    title: str
    text: str


# projects
class StepOut(BaseModel):
    index: int
    total: int
    key: str
    label: str
    route: str


class ProjectOut(BaseModel):
    id: uuid.UUID
    title: str
    city: City
    address: str | None
    status: str
    status_label: str
    step: StepOut
    created_at: datetime
    updated_at: datetime


class ProjectCreate(BaseModel):
    title: str = Field(default="Моя квартира", min_length=1, max_length=120)
    city: City
    address: str | None = Field(default=None, max_length=300)


class ProjectPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    city: City | None = None
    address: str | None = Field(default=None, max_length=300)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("Введите название проекта")
        return v


# events
class EventIn(BaseModel):
    name: str = Field(max_length=60)
    project_id: uuid.UUID | None = None
    props: dict[str, Any] = Field(default_factory=dict)


# plan & apartment
from app.domain.apartment.model import ApartmentModel  # noqa: E402


class IssueOut(BaseModel):
    level: Literal["error", "warning"]
    code: str
    message: str
    element_id: str | None = None


class ApartmentOut(BaseModel):
    version: int
    status: Literal["draft", "confirmed"]
    author: str
    model: ApartmentModel
    issues: list[IssueOut]
    total_area_m2: float
    underlay_url: str | None = None


class ApartmentSave(BaseModel):
    model: ApartmentModel
    base_version: int


class ApartmentCheck(BaseModel):
    model: ApartmentModel


class ApartmentCheckOut(BaseModel):
    model: ApartmentModel
    issues: list[IssueOut]
    total_area_m2: float


class DetectedRooms(BaseModel):
    polygons: list[list[dict[str, int]]]


class ConfirmIn(BaseModel):
    base_version: int


class UploadUrlIn(BaseModel):
    filename: str = Field(max_length=200)
    content_type: str
    size: int = Field(gt=0)


class UploadUrlOut(BaseModel):
    url: str
    fields: dict[str, str]
    file_key: str


class CommitIn(BaseModel):
    file_key: str
    page: int | None = Field(default=None, ge=0)
    area_m2: float | None = Field(
        default=None, ge=10, le=500, description="площадь квартиры по документам, без балконов"
    )
    balcony_m2: float | None = Field(
        default=None, ge=0, le=100, description="площадь балконов и лоджий"
    )


class PlanPage(BaseModel):
    index: int
    url: str


class PlanIssue(BaseModel):
    """Место на плане, которое распознавание просит проверить."""

    code: str
    element_id: str | None = None
    text: str


class PlanJobTaken(ApartmentOut):
    """План в работе у инженера вместе с замечаниями распознавания."""

    recognition_issues: list[PlanIssue] = []


class PlanOut(BaseModel):
    source_id: uuid.UUID | None
    kind: str | None
    pages: list[PlanPage]
    chosen_page: int | None
    suggested_page: int | None = None
    job_status: str | None
    job_stage: Literal["scale", "walls", "openings", "rooms"] | None = None
    job_message: str | None
    underlay_url: str | None
    has_apartment: bool
    # черновик распознавания у инженера, но клиент может открыть его и поправить сам
    draft_ready: bool = False
    measurer_request: bool
    issues: list[PlanIssue] = []
    # почему снимок лучше переснять; пусто, если к качеству вопросов нет
    retake: list[PlanIssue] = []


class PageIn(BaseModel):
    page: int = Field(ge=0)
    source_id: uuid.UUID | None = None


class FromTemplateIn(BaseModel):
    template_id: uuid.UUID


class ManualIn(BaseModel):
    use_underlay: bool = False


class MeasurerIn(BaseModel):
    phone: str = Field(min_length=6, max_length=40)
    address: str = Field(min_length=3, max_length=300)
    preferred_time: str | None = Field(default=None, max_length=120)
    comment: str | None = Field(default=None, max_length=1000)


class TemplateOut(BaseModel):
    id: uuid.UUID
    city: City
    developer: str
    complex_name: str
    building: str | None
    rooms_count: int
    area_m2: float
    is_demo: bool
    model: ApartmentModel


# анкета
class BriefPatch(BaseModel):
    answers: dict[str, Any] = Field(max_length=120)


class BriefStateOut(BaseModel):
    config_version: int
    answers: dict[str, Any]
    plan: dict[str, Any]
    derived: dict[str, Any]
    total: int
    answered: int
    visible: list[str]
    required_missing: list[str]
    completed_at: datetime | None


class BriefPhoto(BaseModel):
    key: str
    tags: list[str]


class BriefPhotosOut(BaseModel):
    photos: list[BriefPhoto]


class PhotoCommitIn(BaseModel):
    file_key: str = Field(max_length=300)


class BriefCompleteOut(BaseModel):
    status: str
    next_route: str


# ТЗ
class ConflictOption(BaseModel):
    id: str
    label: str


class ConflictOut(BaseModel):
    id: str
    level: Literal["conflict", "warning"]
    title: str
    text: str
    why: str
    options: list[ConflictOption]
    chosen: str | None


class TzSection(BaseModel):
    id: str
    title: str
    edit_block: str | None
    items: list[str]


class TzNotes(BaseModel):
    """Как мы поняли «Что мы упустили». pending: разбор можно запросить, running: он уже идёт,
    parsed: пункты готовы, source: показываем слова клиента, none: клиент ничего не написал."""

    status: Literal["none", "pending", "running", "parsed", "source"]
    text: str
    items: list[str]


NoteItem = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_LENGTH)]


class TzNotesIn(BaseModel):
    items: list[NoteItem] = Field(max_length=MAX_ITEMS)


class TzOut(BaseModel):
    profile_version: int
    conflicts: list[ConflictOut]
    sections: list[TzSection]
    tz_text: str
    notes: TzNotes
    confirmed: bool
    unresolved: list[str]


class ResolveIn(BaseModel):
    conflict_id: str = Field(max_length=60)
    option_id: str = Field(max_length=60)


# концепции
class PaletteColor(BaseModel):
    hex: str
    name: str
    code: str


class Callout(BaseModel):
    x: float
    y: float
    label: str


class Collage(BaseModel):
    room: str
    title: str
    image: str | None
    callouts: list[Callout]


class ConceptMaterials(BaseModel):
    floor: str
    walls: str
    kitchen_fronts: str
    backsplash: str
    bath_tile: str
    textile: str
    metal: str


class ConceptOut(BaseModel):
    slug: str
    style: str
    name: str
    tone: str
    detail: int
    accents: str
    tiers: list[str]
    mood: list[str]
    material_tags: list[str]
    palette: list[PaletteColor]
    materials: ConceptMaterials
    description: str
    collages: list[Collage]
    why: list[str]


class ConceptsOut(BaseModel):
    round: int
    rounds_left: int
    offered: list[ConceptOut]
    chosen_slug: str | None
    chosen: ConceptOut | None


class SelectConceptIn(BaseModel):
    slug: str = Field(max_length=80)


# итог и заказ
class SheetOut(BaseModel):
    number: str
    title: str
    scale: str | None
    stage: Literal["base", "tech", "final"]


class Highlight(BaseModel):
    title: str
    items: list[str]


class OrderOut(BaseModel):
    """Заказ для клиента. Внутренние статусы (генерация, проверка, ошибка) клиент не видит:
    до выдачи всё это «готовим проект» (D-054)."""

    id: uuid.UUID
    stage: Literal["preparing", "delivered", "cancelled"]
    created_at: datetime
    delivered_at: datetime | None = None
    pdf_url: str | None = None


class FinishOut(BaseModel):
    apartment: ApartmentModel
    total_area_m2: float
    highlights: list[Highlight]
    concept: ConceptOut
    sheets: list[SheetOut]
    sheets_total: int
    sheet_format: str
    order: OrderOut | None


# админка
class AdminPlanJobOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_title: str
    city: str
    status: str
    created_at: datetime
    has_apartment: bool


class AdminTemplateOut(BaseModel):
    id: uuid.UUID
    slug: str
    city: City
    developer: str
    complex_name: str
    building: str | None
    series: str | None
    rooms_count: int
    area_m2: float
    is_demo: bool
    published: bool
    created_at: datetime


class AdminTemplateIn(BaseModel):
    source_project_id: uuid.UUID
    city: City
    developer: str = Field(min_length=1, max_length=120)
    complex_name: str = Field(min_length=1, max_length=120)
    building: str | None = Field(default=None, max_length=60)
    series: str | None = Field(default=None, max_length=60)
    published: bool = False


class TemplateWorkspaceIn(BaseModel):
    reset: bool = False  # начать заново: черновик снова равен шаблону


class TemplateWorkspaceOut(BaseModel):
    project_id: uuid.UUID


class AdminTemplatePatch(BaseModel):
    source_project_id: uuid.UUID | None = None
    city: City | None = None
    developer: str | None = Field(default=None, min_length=1, max_length=120)
    complex_name: str | None = Field(default=None, min_length=1, max_length=120)
    building: str | None = Field(default=None, max_length=60)
    series: str | None = Field(default=None, max_length=60)
    published: bool | None = None


# как OrderStatus в app/domain/order_status.py: тип во фронте ловит рассинхрон подписей
OrderStatusName = Literal[
    "queued", "generating", "review", "approved", "delivered", "failed", "cancelled"
]


class AdminOrderOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_title: str
    city: str
    status: OrderStatusName
    created_at: datetime
    concept_name: str | None
    total_area_m2: float


class AdminMeasurerOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_title: str
    city: str
    phone: str
    address: str
    preferred_time: str | None
    comment: str | None
    status: str
    created_at: datetime


class StatusIn(BaseModel):
    status: str = Field(max_length=20)


class GenerationJobOut(BaseModel):
    id: uuid.UUID
    status: Literal["queued", "running", "done", "failed"]
    error: str | None
    llm_tokens: int
    created_at: datetime
    finished_at: datetime | None


class HardViolationOut(BaseModel):
    """Жёсткое нарушение (docs/GENERATOR.md 6.1): выдачу останавливает, пока не отмечено
    «решит дизайнер». key = «код:помещение», по нему отметка."""

    key: str
    code: str
    room_id: str
    text: str
    acknowledged: bool


class LayoutItemOut(BaseModel):
    """Предмет на рисунке варианта, мм от левого верхнего угла комнаты."""

    label: str
    x: int
    y: int
    w: int
    h: int


class LayoutGapOut(BaseModel):
    side: Literal["N", "E", "S", "W"]
    start: int
    end: int
    kind: Literal["window", "door"]


class LayoutOptionOut(BaseModel):
    id: str
    items: list[LayoutItemOut]
    dropped: list[str]


class LayoutRoomOut(BaseModel):
    room_id: str
    name: str
    w: int
    h: int
    gaps: list[LayoutGapOut]
    chosen: str
    picked: bool
    options: list[LayoutOptionOut]


class DesignVersionOut(BaseModel):
    id: uuid.UUID
    version: int
    status: Literal["review", "approved"]
    author: Literal["generator", "designer"]
    report: dict[str, Any]
    pdf_url: str | None
    previews: list[str]  # ссылки на PNG листов по порядку страниц
    preview_titles: list[str]  # подписи превью по штампам листов
    hard: list[HardViolationOut]
    soft: list[str]
    designer_todo: list[str]
    layouts: list[LayoutRoomOut]
    note: str
    created_at: datetime


class OrderDesignOut(BaseModel):
    """Проект заказа для админки: статус, последняя задача генерации и последняя версия."""

    order_id: uuid.UUID
    order_status: OrderStatusName
    delivered_at: datetime | None
    job: GenerationJobOut | None
    design: DesignVersionOut | None
    versions: int


class RegenerateIn(BaseModel):
    """Расстановки, выбранные дизайнером: комната и подпись варианта из отчёта версии (D-092)."""

    layout_picks: dict[str, str] = Field(default_factory=dict, max_length=50)


class DesignPatchIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)
    acknowledged: list[str] | None = Field(default=None, max_length=200)


# ------------------------------------------------------------------ админка P1: люди и проекты
class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    created_at: datetime
    projects: int


class AdminProjectRow(BaseModel):
    id: uuid.UUID
    title: str
    city: str
    status: str
    status_label: str
    step: str
    owner_email: str
    updated_at: datetime
    archived: bool


class AdminOwnerOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str


class AdminEventOut(BaseModel):
    name: str
    ts: datetime
    props: dict[str, Any]


class AdminPhotoOut(BaseModel):
    url: str
    tags: list[str]


class AdminBriefItem(BaseModel):
    question: str
    answer: str
    photos: list[AdminPhotoOut]  # только у вопросов типа photos, у остальных пусто


class AdminBriefBlock(BaseModel):
    title: str
    items: list[AdminBriefItem]


class AdminBriefOut(BaseModel):
    answered: int
    total: int
    completed_at: datetime | None
    blocks: list[AdminBriefBlock]


class AdminRefOut(BaseModel):
    id: uuid.UUID
    status: OrderStatusName


class AdminProjectOut(AdminProjectRow):
    address: str | None
    created_at: datetime
    owner: AdminOwnerOut
    events: list[AdminEventOut]
    brief: AdminBriefOut | None
    concept: str | None
    order: AdminRefOut | None


class FunnelStatusOut(BaseModel):
    status: str
    label: str
    count: int


class FunnelStepOut(BaseModel):
    title: str
    started: int
    done: int
    median_s: int | None
    p90_s: int | None


class FunnelBlockOut(BaseModel):
    block_id: str
    title: str
    count: int


class FunnelOut(BaseModel):
    days: int
    projects: int  # созданы за период, без архива
    statuses: list[FunnelStatusOut]  # все неархивные проекты сейчас
    steps: list[FunnelStepOut]  # проекты, созданные за период
    brief_exit: list[FunnelBlockOut]  # незаконченные анкеты проектов за период
    brief_exit_partial: bool  # посчитаны не все: только последние 500 застрявших в анкете
