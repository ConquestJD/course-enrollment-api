import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.errors import register_error_handlers
from app.routers import admin, auth, courses, enrollments, payments

DESCRIPTION = """
Course enrollment API with seat reservations, JWT authentication and online payments
through **Izipay** (Krypton REST API V4).

**Flow:** register → login → enroll in a course (a seat is reserved) → checkout (get a
form token for the payment form) → Izipay notifies `/payments/notifications` → the
enrollment becomes active.

With `PAYMENT_PROVIDER=fake` you can finish a payment with `POST /dev/payments/{order_id}/simulate`.
"""


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)

    app = FastAPI(title=settings.app_name, version="1.0.0", description=DESCRIPTION)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)

    app.include_router(auth.router)
    app.include_router(courses.router)
    app.include_router(enrollments.router)
    app.include_router(payments.router)
    app.include_router(admin.router)
    if settings.payment_provider == "fake" and settings.environment != "production":
        app.include_router(payments.dev_router)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
