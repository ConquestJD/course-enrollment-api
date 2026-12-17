from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.deps import DbSession
from app.errors import NotFoundError
from app.models import Course
from app.schemas import CourseOut, Page
from app.services import seats_left_by_course

router = APIRouter(prefix="/courses", tags=["courses"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def to_course_out(course: Course, seats_left: int) -> CourseOut:
    return CourseOut.model_validate(
        {
            **{c: getattr(course, c) for c in CourseOut.model_fields if c != "seats_left"},
            "seats_left": seats_left,
        }
    )


def paginate_courses(db: Session, stmt: Select, limit: int, offset: int) -> Page[CourseOut]:
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    courses = list(
        db.scalars(
            stmt.order_by(Course.starts_on.is_(None), Course.starts_on, Course.id)
            .limit(limit)
            .offset(offset)
        )
    )
    seats = seats_left_by_course(db, courses)
    return Page[CourseOut](
        items=[to_course_out(c, seats[c.id]) for c in courses],
        total=total,
        limit=limit,
        offset=offset,
    )


def search(stmt: Select, q: str | None) -> Select:
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(Course.title.ilike(pattern), Course.description.ilike(pattern)))
    return stmt


@router.get("", response_model=Page[CourseOut])
def list_courses(
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[CourseOut]:
    stmt = search(select(Course).where(Course.is_published.is_(True)), q)
    return paginate_courses(db, stmt, limit, offset)


@router.get("/{slug}", response_model=CourseOut)
def get_course(slug: str, db: DbSession) -> CourseOut:
    course = db.scalar(select(Course).where(Course.slug == slug, Course.is_published.is_(True)))
    if course is None:
        raise NotFoundError("Course not found")
    return to_course_out(course, seats_left_by_course(db, [course])[course.id])
