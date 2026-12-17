"""Helpers for the Krypton V4 notification format used by Izipay.

The gateway posts a form with:
  kr-answer            JSON string with the order and its transactions
  kr-hash              HMAC-SHA256 (hex) of kr-answer
  kr-hash-algorithm    "sha256_hmac"
  kr-hash-key          "password" for IPN (server to server), "sha256_hmac" for the browser return
"""

import hashlib
import hmac
import json
from collections.abc import Mapping

from app.payments.base import InvalidNotificationError, PaymentNotification

SUPPORTED_ALGORITHM = "sha256_hmac"


def compute_hash(answer: str, key: str) -> str:
    return hmac.new(key.encode(), answer.encode(), hashlib.sha256).hexdigest()


def verify_hash(answer: str, received: str, key: str) -> bool:
    if not key or not received:
        return False
    return hmac.compare_digest(compute_hash(answer, key), received.strip().lower())


def parse_answer(answer: str) -> PaymentNotification:
    try:
        data = json.loads(answer)
        details = data["orderDetails"]
        transactions = data.get("transactions") or [{}]
        return PaymentNotification(
            order_id=str(details["orderId"]),
            order_status=str(data["orderStatus"]),
            amount_cents=int(details["orderTotalAmount"]),
            currency=str(details["orderCurrency"]),
            transaction_id=transactions[0].get("uuid"),
        )
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise InvalidNotificationError("malformed kr-answer") from exc


def read_signed_form(form: Mapping[str, str], key_for: Mapping[str, str]) -> PaymentNotification:
    """Validate a Krypton form. ``key_for`` maps a kr-hash-key value to the secret to use."""
    answer = form.get("kr-answer")
    received = form.get("kr-hash")
    if not answer or not received:
        raise InvalidNotificationError("missing kr-answer or kr-hash")
    algorithm = form.get("kr-hash-algorithm", SUPPORTED_ALGORITHM)
    if algorithm != SUPPORTED_ALGORITHM:
        raise InvalidNotificationError(f"unsupported hash algorithm: {algorithm}")
    key = key_for.get(form.get("kr-hash-key", "password"), "")
    if not verify_hash(answer, received, key):
        raise InvalidNotificationError("invalid signature")
    return parse_answer(answer)


def build_signed_form(answer: dict, key: str, hash_key: str = "password") -> dict[str, str]:
    """Build a notification the way the gateway does. Used by tests and the dev simulator."""
    raw = json.dumps(answer, separators=(",", ":"))
    return {
        "kr-answer": raw,
        "kr-hash": compute_hash(raw, key),
        "kr-hash-algorithm": SUPPORTED_ALGORITHM,
        "kr-hash-key": hash_key,
    }
