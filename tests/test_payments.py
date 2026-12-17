import pytest

from app.models import Payment, PaymentStatus
from app.payments import krypton
from tests.conftest import FAKE_SECRET


@pytest.fixture
def pending(client, student_headers, make_course):
    course = make_course(price_cents=35000)
    enrollment = client.post(
        "/enrollments", json={"course_id": course.id}, headers=student_headers
    ).json()
    return enrollment


def checkout(client, headers, enrollment_id):
    return client.post(f"/enrollments/{enrollment_id}/checkout", headers=headers)


def notify(client, order_id, status="PAID", amount=35000, currency="PEN", key=FAKE_SECRET):
    answer = {
        "orderStatus": status,
        "orderDetails": {
            "orderId": order_id,
            "orderTotalAmount": amount,
            "orderCurrency": currency,
        },
        "transactions": [{"uuid": "tx-123", "status": status}],
    }
    return client.post("/payments/notifications", data=krypton.build_signed_form(answer, key))


def enrollment_status(client, headers):
    return client.get("/enrollments/me", headers=headers).json()[0]["status"]


def test_checkout_creates_a_payment_and_returns_a_form_token(client, db, student_headers, pending):
    response = checkout(client, student_headers, pending["id"])
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "fake"
    assert body["amount_cents"] == 35000 and body["currency"] == "PEN"
    assert body["form_token"] == f"fake-token-{body['order_id']}"
    payment = db.query(Payment).one()
    assert payment.status == PaymentStatus.CREATED


def test_paid_notification_activates_the_enrollment(client, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    response = notify(client, order_id)
    assert response.json() == {"status": "paid"}
    assert enrollment_status(client, student_headers) == "active"


def test_notifications_are_idempotent(client, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    notify(client, order_id)
    assert notify(client, order_id).json() == {"status": "already_processed"}
    # A late "UNPAID" for an order that was already paid changes nothing.
    assert notify(client, order_id, status="UNPAID").json() == {"status": "already_processed"}
    assert enrollment_status(client, student_headers) == "active"


def test_bad_signature_is_rejected(client, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    response = notify(client, order_id, key="not-the-secret")
    assert response.status_code == 400
    assert enrollment_status(client, student_headers) == "pending_payment"


def test_tampered_answer_is_rejected(client, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    answer = {
        "orderStatus": "PAID",
        "orderDetails": {"orderId": order_id, "orderTotalAmount": 1, "orderCurrency": "PEN"},
    }
    form = krypton.build_signed_form(answer, FAKE_SECRET)
    form["kr-answer"] = form["kr-answer"].replace('"orderTotalAmount":1', '"orderTotalAmount":2')
    assert client.post("/payments/notifications", data=form).status_code == 400


def test_amount_mismatch_does_not_activate(client, db, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    assert notify(client, order_id, amount=100).json() == {"status": "rejected"}
    assert enrollment_status(client, student_headers) == "pending_payment"
    assert db.query(Payment).one().status == PaymentStatus.FAILED


def test_unpaid_notification_marks_payment_failed(client, db, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    assert notify(client, order_id, status="UNPAID").json() == {"status": "failed"}
    assert db.query(Payment).one().status == PaymentStatus.FAILED
    # The student can try again with a new checkout.
    assert checkout(client, student_headers, pending["id"]).status_code == 200


def test_unknown_order_is_ignored(client):
    assert notify(client, "ENR999-DEADBEEF").json() == {"status": "ignored"}


def test_cannot_checkout_an_active_enrollment(client, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    notify(client, order_id)
    assert checkout(client, student_headers, pending["id"]).status_code == 409


def test_dev_simulator_completes_a_payment(client, student_headers, pending):
    order_id = checkout(client, student_headers, pending["id"]).json()["order_id"]
    response = client.post(f"/dev/payments/{order_id}/simulate")
    assert response.json() == {"status": "paid"}
    assert enrollment_status(client, student_headers) == "active"
