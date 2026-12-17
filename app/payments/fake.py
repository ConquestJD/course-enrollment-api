from collections.abc import Mapping

from app.payments import krypton
from app.payments.base import CheckoutRequest, CheckoutSession, PaymentNotification


class FakeProvider:
    """Offline provider for local development and tests.

    It speaks the same notification format as Izipay (kr-answer + HMAC), signed with
    FAKE_PAYMENT_SECRET, so the whole payment flow can be exercised without credentials.
    """

    name = "fake"

    def __init__(self, secret: str) -> None:
        self.secret = secret

    def create_checkout(self, request: CheckoutRequest) -> CheckoutSession:
        return CheckoutSession(form_token=f"fake-token-{request.order_id}", public_key=None)

    def parse_notification(self, form: Mapping[str, str]) -> PaymentNotification:
        keys = {"password": self.secret, "sha256_hmac": self.secret}
        return krypton.read_signed_form(form, keys)
