from app.core.config import get_settings
from app.payments.base import PaymentProvider
from app.payments.fake import FakeProvider
from app.payments.izipay import IzipayProvider


def get_payment_provider() -> PaymentProvider:
    settings = get_settings()
    if settings.payment_provider == "izipay":
        return IzipayProvider.from_settings(settings)
    return FakeProvider(settings.fake_payment_secret)
