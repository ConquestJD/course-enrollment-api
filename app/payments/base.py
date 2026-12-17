from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


class PaymentProviderError(Exception):
    """The payment gateway rejected the request or could not be reached."""


class InvalidNotificationError(Exception):
    """A payment notification is malformed or its signature does not match."""


@dataclass(frozen=True)
class CheckoutRequest:
    order_id: str
    amount_cents: int
    currency: str
    customer_email: str


@dataclass(frozen=True)
class CheckoutSession:
    form_token: str
    public_key: str | None


@dataclass(frozen=True)
class PaymentNotification:
    order_id: str
    order_status: str  # PAID, UNPAID, RUNNING, ABANDONED...
    amount_cents: int
    currency: str
    transaction_id: str | None


class PaymentProvider(Protocol):
    name: str

    def create_checkout(self, request: CheckoutRequest) -> CheckoutSession:
        """Ask the gateway for a one-time form token to render its payment form."""
        ...

    def parse_notification(self, form: Mapping[str, str]) -> PaymentNotification:
        """Verify the signature of a server-to-server notification (IPN) and parse it."""
        ...
