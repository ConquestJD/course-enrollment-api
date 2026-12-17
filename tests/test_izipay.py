import base64
import json

import httpx
import pytest

from app.payments import krypton
from app.payments.base import CheckoutRequest, InvalidNotificationError, PaymentProviderError
from app.payments.izipay import IzipayProvider

REQUEST = CheckoutRequest(
    order_id="ENR1-ABCD1234", amount_cents=35000, currency="PEN", customer_email="a@example.com"
)


def provider(handler) -> IzipayProvider:
    return IzipayProvider(
        api_url="https://api.example.test",
        shop_id="12345678",
        password="testpassword_dummy",
        public_key="12345678:testpublickey_dummy",
        hmac_key="dummy-hmac-key",
        transport=httpx.MockTransport(handler),
    )


def test_create_checkout_calls_the_v4_api():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"status": "SUCCESS", "answer": {"formToken": "tok-1"}})

    session = provider(handler).create_checkout(REQUEST)

    assert session.form_token == "tok-1"
    assert session.public_key == "12345678:testpublickey_dummy"
    assert seen["url"] == "https://api.example.test/api-payment/V4/Charge/CreatePayment"
    expected = base64.b64encode(b"12345678:testpassword_dummy").decode()
    assert seen["auth"] == f"Basic {expected}"
    assert seen["body"] == {
        "amount": 35000,
        "currency": "PEN",
        "orderId": "ENR1-ABCD1234",
        "customer": {"email": "a@example.com"},
    }


def test_gateway_error_is_raised():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"status": "ERROR", "answer": {"errorCode": "INT_905", "errorMessage": "bad"}}
        )

    with pytest.raises(PaymentProviderError, match="bad"):
        provider(handler).create_checkout(REQUEST)


def test_network_error_is_raised():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(PaymentProviderError):
        provider(handler).create_checkout(REQUEST)


ANSWER = {
    "orderStatus": "PAID",
    "orderDetails": {"orderId": "ENR1-ABCD1234", "orderTotalAmount": 35000, "orderCurrency": "PEN"},
    "transactions": [{"uuid": "tx-1"}],
}


def test_ipn_is_verified_with_the_password():
    form = krypton.build_signed_form(ANSWER, "testpassword_dummy", hash_key="password")
    notification = provider(lambda r: httpx.Response(500)).parse_notification(form)
    assert notification.order_id == "ENR1-ABCD1234"
    assert notification.amount_cents == 35000
    assert notification.transaction_id == "tx-1"


def test_browser_return_is_verified_with_the_hmac_key():
    form = krypton.build_signed_form(ANSWER, "dummy-hmac-key", hash_key="sha256_hmac")
    assert provider(lambda r: httpx.Response(500)).parse_notification(form).order_status == "PAID"


def test_wrong_key_or_algorithm_is_rejected():
    izipay = provider(lambda r: httpx.Response(500))
    signed_with_hmac_key = krypton.build_signed_form(ANSWER, "dummy-hmac-key", hash_key="password")
    with pytest.raises(InvalidNotificationError):
        izipay.parse_notification(signed_with_hmac_key)

    form = krypton.build_signed_form(ANSWER, "testpassword_dummy")
    form["kr-hash-algorithm"] = "md5"
    with pytest.raises(InvalidNotificationError):
        izipay.parse_notification(form)


def test_malformed_answer_is_rejected():
    form = {"kr-answer": "not json", "kr-hash": krypton.compute_hash("not json", "k")}
    with pytest.raises(InvalidNotificationError):
        krypton.read_signed_form(form, {"password": "k"})
