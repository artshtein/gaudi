import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

City = Literal["moscow", "spb", "other"]


class ErrorBody(BaseModel):
    code: str
    message: str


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


# events
class EventIn(BaseModel):
    name: str = Field(max_length=60)
    project_id: uuid.UUID | None = None
    props: dict[str, Any] = Field(default_factory=dict)
