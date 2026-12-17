from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.deps import AdminUser, DbSession
from app.errors import ConflictError, NotFoundError
from app.models import Course, Enrollment, EnrollmentStatus
from app.routers.courses import Limit, Offset, paginate_courses, search, to_course_out
from app.schemas import AdminEnrollmentOut, CourseIn, CourseOut, CourseUpdate, Page
from app.services import seats_left_by_course

router = APIRouter(prefix="/admin", tags=["admin"])


def _slug_taken(db: DbSession, slug: str, exclude_id: int | None = None) -> bool:
    stmt = select(Course.id).where(Course.slug == slug)
    if exclude_id is not None:
        stmt = stmt.where(Course.id != exclude_id)
    return db.scalar(stmt) is not None


def _commit_course(db: DbSession, course: Course) -> CourseOut:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("A course with this slug already exists") from None
    db.refresh(course)
    return to_course_out(course, seats_left_by_course(db, [course])[course.id])


@router.get("/courses", response_model=Page[CourseOut])
def list_all_courses(
    _: AdminUser,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[CourseOut]:
    """All courses, including unpublished drafts."""
    return paginate_courses(db, search(select(Course), q), limit, offset)


@router.post("/courses", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(data: CourseIn, _: AdminUser, db: DbSession) -> CourseOut:
    if _slug_taken(db, data.slug):
        raise ConflictError("A course with this slug already exists")
    course = Course(**data.model_dump())
    db.add(course)
    return _commit_course(db, course)


@router.patch("/courses/{course_id}", response_model=CourseOut)
def update_course(course_id: int, data: CourseUpdate, _: AdminUser, db: DbSession) -> CourseOut:
    course = db.get(Course, course_id)
    if course is None:
        raise NotFoundError("Course not found")
    changes = data.model_dump(exclude_unset=True)
    if "slug" in changes and _slug_taken(db, changes["slug"], exclude_id=course.id):
        raise ConflictError("A course with this slug already exists")
    for field, value in changes.items():
        setattr(course, field, value)
    return _commit_course(db, course)


@router.get("/enrollments", response_model=Page[AdminEnrollmentOut])
def list_enrollments(
    _: AdminUser,
    db: DbSession,
    course_id: int | None = None,
    status_filter: Annotated[EnrollmentStatus | None, Query(alias="status")] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AdminEnrollmentOut]:
    stmt = select(Enrollment)
    if course_id is not None:
        stmt = stmt.where(Enrollment.course_id == course_id)
    if status_filter is not None:
        stmt = stmt.where(Enrollment.status == status_filter)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.options(selectinload(Enrollment.student), selectinload(Enrollment.course))
        .order_by(Enrollment.created_at.desc(), Enrollment.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return Page[AdminEnrollmentOut](
        items=[AdminEnrollmentOut.model_validate(e) for e in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
