from datetime import date, datetime
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models import EnrollmentStatus, Role

T = TypeVar("T")

Slug = Annotated[str, Field(min_length=3, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# --- Auth -------------------------------------------------------------------


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def _bcrypt_limit(cls, value: str) -> str:
        if len(value.encode()) > 72:
            raise ValueError("password is too long")
        return value


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role


# --- Courses ----------------------------------------------------------------


class CourseIn(BaseModel):
    slug: Slug
    title: str = Field(min_length=3, max_length=200)
    description: str = ""
    price_cents: int = Field(ge=0, description="Price in cents. 0 means a free course.")
    currency: Currency = "PEN"
    seats: int = Field(ge=1, le=10_000)
    starts_on: date | None = None
    is_published: bool = False


class CourseUpdate(BaseModel):
    slug: Slug | None = None
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = None
    price_cents: int | None = Field(default=None, ge=0)
    currency: Currency | None = None
    seats: int | None = Field(default=None, ge=1, le=10_000)
    starts_on: date | None = None
    is_published: bool | None = None


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    description: str
    price_cents: int
    currency: str
    seats: int
    seats_left: int
    starts_on: date | None
    is_published: bool


class CourseSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    price_cents: int
    currency: str


# --- Enrollments ------------------------------------------------------------


class EnrollIn(BaseModel):
    course_id: int


class EnrollmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: EnrollmentStatus
    course: CourseSummary
    created_at: datetime
    activated_at: datetime | None


class AdminEnrollmentOut(EnrollmentOut):
    student: UserOut


class CheckoutOut(BaseModel):
    provider: str
    order_id: str
    amount_cents: int
    currency: str
    form_token: str
    public_key: str | None = Field(
        default=None, description="Public key for the Izipay embedded form (None for fake)."
    )


class NotificationResult(BaseModel):
    status: str
