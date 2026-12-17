import logging
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Query, status
from sqlalchemy import select

from app import services
from app.deps import DbSession, Provider
from app.errors import NotFoundError
from app.models import Payment
from app.payments import krypton
from app.payments.base import InvalidNotificationError
from app.schemas import NotificationResult

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payments", tags=["payments"])
dev_router = APIRouter(prefix="/dev", tags=["dev"])


@router.post("/notifications", response_model=NotificationResult)
def payment_notification(
    db: DbSession,
    provider: Provider,
    kr_answer: Annotated[str, Form(alias="kr-answer")],
    kr_hash: Annotated[str, Form(alias="kr-hash")],
    kr_hash_algorithm: Annotated[str, Form(alias="kr-hash-algorithm")] = "sha256_hmac",
    kr_hash_key: Annotated[str, Form(alias="kr-hash-key")] = "password",
) -> NotificationResult:
    """IPN endpoint. Configure `https://<your-api>/payments/notifications` in Izipay.

    The signature is checked before anything is read, and processing is idempotent:
    the gateway may send the same notification several times.
    """
    form = {
        "kr-answer": kr_answer,
        "kr-hash": kr_hash,
        "kr-hash-algorithm": kr_hash_algorithm,
        "kr-hash-key": kr_hash_key,
    }
    try:
        notification = provider.parse_notification(form)
    except InvalidNotificationError as exc:
        logger.warning("Rejected payment notification: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return NotificationResult(status=services.apply_notification(db, notification))


@dev_router.post("/payments/{order_id}/simulate", response_model=NotificationResult)
def simulate_payment(
    order_id: str,
    db: DbSession,
    provider: Provider,
    order_status: Annotated[str, Query(alias="status", pattern="^(PAID|UNPAID)$")] = "PAID",
) -> NotificationResult:
    """Only with PAYMENT_PROVIDER=fake: send yourself a signed notification, as Izipay would."""
    payment = db.scalar(select(Payment).where(Payment.order_id == order_id))
    if payment is None:
        raise NotFoundError("Payment not found")
    answer = {
        "orderStatus": order_status,
        "orderDetails": {
            "orderId": payment.order_id,
            "orderTotalAmount": payment.amount_cents,
            "orderCurrency": payment.currency,
        },
        "transactions": [{"uuid": f"sim-{payment.order_id}", "status": order_status}],
    }
    form = krypton.build_signed_form(answer, getattr(provider, "secret", ""))
    notification = provider.parse_notification(form)
    return NotificationResult(status=services.apply_notification(db, notification))
