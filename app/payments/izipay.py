import logging
from collections.abc import Mapping

import httpx

from app.core.config import Settings
from app.payments import krypton
from app.payments.base import (
    CheckoutRequest,
    CheckoutSession,
    PaymentNotification,
    PaymentProviderError,
)

logger = logging.getLogger(__name__)

CREATE_PAYMENT_PATH = "/api-payment/V4/Charge/CreatePayment"


class IzipayProvider:
    """Izipay through the Krypton REST API V4 (embedded form + IPN).

    Credentials come from the Izipay back office. Use the TEST shop password and
    public key while developing: no real card is ever charged in test mode.
    """

    name = "izipay"

    def __init__(
        self,
        *,
        api_url: str,
        shop_id: str,
        password: str,
        public_key: str,
        hmac_key: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 15.0,
    ) -> None:
        self._api_url = api_url.rstrip("/")
        self._shop_id = shop_id
        self._password = password
        self._public_key = public_key
        self._hmac_key = hmac_key
        self._transport = transport
        self._timeout = timeout

    @classmethod
    def from_settings(cls, settings: Settings) -> "IzipayProvider":
        return cls(
            api_url=settings.izipay_api_url,
            shop_id=settings.izipay_shop_id,
            password=settings.izipay_password,
            public_key=settings.izipay_public_key,
            hmac_key=settings.izipay_hmac_key,
        )

    def create_checkout(self, request: CheckoutRequest) -> CheckoutSession:
        body = {
            "amount": request.amount_cents,
            "currency": request.currency,
            "orderId": request.order_id,
            "customer": {"email": request.customer_email},
        }
        try:
            with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                response = client.post(
                    f"{self._api_url}{CREATE_PAYMENT_PATH}",
                    json=body,
                    auth=(self._shop_id, self._password),
                )
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Izipay request failed: %s", exc)
            raise PaymentProviderError("Payment gateway unavailable") from exc

        if response.status_code != 200 or data.get("status") != "SUCCESS":
            answer = data.get("answer") or {}
            logger.warning(
                "Izipay rejected order %s: %s %s",
                request.order_id,
                answer.get("errorCode"),
                answer.get("errorMessage"),
            )
            raise PaymentProviderError(answer.get("errorMessage") or "Payment gateway error")

        try:
            form_token = data["answer"]["formToken"]
        except (KeyError, TypeError) as exc:
            raise PaymentProviderError("Payment gateway returned no form token") from exc
        return CheckoutSession(form_token=form_token, public_key=self._public_key)

    def parse_notification(self, form: Mapping[str, str]) -> PaymentNotification:
        # IPN is signed with the shop password; the browser return with the HMAC key.
        keys = {"password": self._password, "sha256_hmac": self._hmac_key}
        return krypton.read_signed_form(form, keys)
