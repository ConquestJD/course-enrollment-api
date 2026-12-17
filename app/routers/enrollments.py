from fastapi import APIRouter, status
from sqlalchemy import select

from app import services
from app.deps import CurrentUser, DbSession, Provider
from app.models import Enrollment
from app.schemas import CheckoutOut, EnrollIn, EnrollmentOut

router = APIRouter(prefix="/enrollments", tags=["enrollments"])


@router.post("", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED)
def enroll(data: EnrollIn, user: CurrentUser, db: DbSession) -> Enrollment:
    """Reserve a seat. Paid courses start as `pending_payment`; free ones are active at once."""
    return services.enroll(db, user, data.course_id)


@router.get("/me", response_model=list[EnrollmentOut])
def my_enrollments(user: CurrentUser, db: DbSession) -> list[Enrollment]:
    return list(
        db.scalars(
            select(Enrollment)
            .where(Enrollment.student_id == user.id)
            .order_by(Enrollment.created_at.desc(), Enrollment.id.desc())
        )
    )


@router.post("/{enrollment_id}/checkout", response_model=CheckoutOut)
def checkout(
    enrollment_id: int, user: CurrentUser, db: DbSession, provider: Provider
) -> CheckoutOut:
    """Create a payment and return the form token the frontend uses to show the payment form."""
    return services.start_checkout(db, provider, user, enrollment_id)


@router.post("/{enrollment_id}/cancel", response_model=EnrollmentOut)
def cancel(enrollment_id: int, user: CurrentUser, db: DbSession) -> Enrollment:
    return services.cancel(db, user, enrollment_id)
