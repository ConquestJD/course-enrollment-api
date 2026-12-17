"""Business rules for enrollments and payments, kept out of the HTTP layer."""

import logging
import secrets
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.errors import ConflictError, NotFoundError, PaymentGatewayError
from app.models import (
    Course,
    Enrollment,
    EnrollmentStatus,
    Payment,
    PaymentStatus,
    User,
    utcnow,
)
from app.payments.base import (
    CheckoutRequest,
    PaymentNotification,
    PaymentProvider,
    PaymentProviderError,
)
from app.schemas import CheckoutOut

logger = logging.getLogger(__name__)

FAILED_ORDER_STATUSES = {"UNPAID", "ABANDONED", "REFUSED", "CANCELLED", "ERROR"}


# --- Seats --------------------------------------------------------------------


def _reservation_cutoff(now: datetime) -> datetime:
    return now - timedelta(minutes=get_settings().reservation_minutes)


def _occupies_seat(now: datetime):
    """Active enrollments and pending ones whose reservation has not expired hold a seat."""
    return or_(
        Enrollment.status == EnrollmentStatus.ACTIVE,
        and_(
            Enrollment.status == EnrollmentStatus.PENDING_PAYMENT,
            Enrollment.reserved_at >= _reservation_cutoff(now),
        ),
    )


def reservation_is_valid(enrollment: Enrollment, now: datetime | None = None) -> bool:
    now = now or utcnow()
    return (
        enrollment.status == EnrollmentStatus.PENDING_PAYMENT
        and enrollment.reserved_at >= _reservation_cutoff(now)
    )


def seats_left_by_course(db: Session, courses: list[Course]) -> dict[int, int]:
    if not courses:
        return {}
    now = utcnow()
    rows = db.execute(
        select(Enrollment.course_id, func.count())
        .where(Enrollment.course_id.in_([c.id for c in courses]), _occupies_seat(now))
        .group_by(Enrollment.course_id)
    ).all()
    taken = dict(rows)
    return {c.id: max(c.seats - taken.get(c.id, 0), 0) for c in courses}


def _seats_left(db: Session, course: Course, exclude_enrollment_id: int | None = None) -> int:
    stmt = select(func.count()).where(Enrollment.course_id == course.id, _occupies_seat(utcnow()))
    if exclude_enrollment_id is not None:
        stmt = stmt.where(Enrollment.id != exclude_enrollment_id)
    return max(course.seats - (db.scalar(stmt) or 0), 0)


def _lock_course(db: Session, course_id: int) -> Course | None:
    # Row lock on MySQL so two students can't take the last seat at the same time.
    return db.execute(
        select(Course).where(Course.id == course_id).with_for_update()
    ).scalar_one_or_none()


# --- Enrollments --------------------------------------------------------------


def enroll(db: Session, student: User, course_id: int) -> Enrollment:
    course = _lock_course(db, course_id)
    if course is None or not course.is_published:
        raise NotFoundError("Course not found")

    existing = db.scalar(
        select(Enrollment).where(
            Enrollment.student_id == student.id, Enrollment.course_id == course.id
        )
    )
    now = utcnow()
    if existing is not None:
        if existing.status == EnrollmentStatus.ACTIVE:
            raise ConflictError("You are already enrolled in this course")
        if reservation_is_valid(existing, now):
            raise ConflictError("You already have an enrollment pending payment for this course")

    if _seats_left(db, course, exclude_enrollment_id=existing.id if existing else None) <= 0:
        raise ConflictError("There are no seats left for this course")

    # A cancelled or expired enrollment is reused, so a student has one row per course.
    enrollment = existing or Enrollment(student_id=student.id, course_id=course.id)
    enrollment.reserved_at = now
    if course.price_cents == 0:
        enrollment.status = EnrollmentStatus.ACTIVE
        enrollment.activated_at = now
    else:
        enrollment.status = EnrollmentStatus.PENDING_PAYMENT
        enrollment.activated_at = None
    db.add(enrollment)
    db.commit()
    db.refresh(enrollment)
    return enrollment


def get_own_enrollment(db: Session, student: User, enrollment_id: int) -> Enrollment:
    enrollment = db.get(Enrollment, enrollment_id)
    if enrollment is None or enrollment.student_id != student.id:
        raise NotFoundError("Enrollment not found")
    return enrollment


def cancel(db: Session, student: User, enrollment_id: int) -> Enrollment:
    enrollment = get_own_enrollment(db, student, enrollment_id)
    if enrollment.status != EnrollmentStatus.PENDING_PAYMENT:
        raise ConflictError("Only enrollments pending payment can be cancelled")
    enrollment.status = EnrollmentStatus.CANCELLED
    db.commit()
    db.refresh(enrollment)
    return enrollment


# --- Payments -----------------------------------------------------------------


def new_order_id(enrollment_id: int) -> str:
    return f"ENR{enrollment_id}-{secrets.token_hex(4).upper()}"


def start_checkout(
    db: Session, provider: PaymentProvider, student: User, enrollment_id: int
) -> CheckoutOut:
    enrollment = get_own_enrollment(db, student, enrollment_id)
    if enrollment.status != EnrollmentStatus.PENDING_PAYMENT:
        raise ConflictError("Only enrollments pending payment can be paid")

    course = _lock_course(db, enrollment.course_id)
    if course is None:
        raise NotFoundError("Course not found")
    if not reservation_is_valid(enrollment):
        # The reservation expired: take the seat again if one is still free.
        if _seats_left(db, course, exclude_enrollment_id=enrollment.id) <= 0:
            raise ConflictError("Your reservation expired and there are no seats left")
        enrollment.reserved_at = utcnow()

    payment = Payment(
        enrollment_id=enrollment.id,
        provider=provider.name,
        order_id=new_order_id(enrollment.id),
        amount_cents=course.price_cents,
        currency=course.currency,
        status=PaymentStatus.CREATED,
    )
    db.add(payment)
    db.flush()

    try:
        session = provider.create_checkout(
            CheckoutRequest(
                order_id=payment.order_id,
                amount_cents=payment.amount_cents,
                currency=payment.currency,
                customer_email=student.email,
            )
        )
    except PaymentProviderError as exc:
        db.rollback()
        raise PaymentGatewayError(str(exc)) from exc

    db.commit()
    return CheckoutOut(
        provider=provider.name,
        order_id=payment.order_id,
        amount_cents=payment.amount_cents,
        currency=payment.currency,
        form_token=session.form_token,
        public_key=session.public_key,
    )


def apply_notification(db: Session, notification: PaymentNotification) -> str:
    """Apply a verified gateway notification. Safe to call more than once (idempotent)."""
    payment = db.execute(
        select(Payment).where(Payment.order_id == notification.order_id).with_for_update()
    ).scalar_one_or_none()
    if payment is None:
        logger.warning("Notification for unknown order %s", notification.order_id)
        return "ignored"
    if payment.status == PaymentStatus.PAID:
        return "already_processed"

    if notification.order_status == "PAID":
        if (
            notification.amount_cents != payment.amount_cents
            or notification.currency != payment.currency
        ):
            logger.error(
                "Amount mismatch for order %s: expected %s %s, got %s %s",
                payment.order_id,
                payment.amount_cents,
                payment.currency,
                notification.amount_cents,
                notification.currency,
            )
            payment.status = PaymentStatus.FAILED
            db.commit()
            return "rejected"

        now = utcnow()
        payment.status = PaymentStatus.PAID
        payment.paid_at = now
        payment.provider_transaction_id = notification.transaction_id
        enrollment = payment.enrollment
        # The student paid, so the enrollment is activated even if it was cancelled or
        # its reservation expired in the meantime.
        if enrollment.status != EnrollmentStatus.ACTIVE:
            enrollment.status = EnrollmentStatus.ACTIVE
            enrollment.activated_at = now
        db.commit()
        return "paid"

    if notification.order_status in FAILED_ORDER_STATUSES:
        payment.status = PaymentStatus.FAILED
        db.commit()
        return "failed"

    return "pending"
