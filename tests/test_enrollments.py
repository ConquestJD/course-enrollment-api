from datetime import timedelta

from app.models import Enrollment, EnrollmentStatus, utcnow
from tests.conftest import auth_headers


def enroll(client, headers, course_id):
    return client.post("/enrollments", json={"course_id": course_id}, headers=headers)


def test_paid_course_starts_pending_payment(client, student_headers, make_course):
    course = make_course(price_cents=30000)
    response = enroll(client, student_headers, course.id)
    assert response.status_code == 201
    assert response.json()["status"] == "pending_payment"
    assert response.json()["course"]["slug"] == course.slug


def test_free_course_is_active_at_once(client, student_headers, make_course):
    course = make_course(price_cents=0)
    body = enroll(client, student_headers, course.id).json()
    assert body["status"] == "active" and body["activated_at"] is not None


def test_cannot_enroll_twice(client, student_headers, make_course):
    course = make_course()
    enroll(client, student_headers, course.id)
    assert enroll(client, student_headers, course.id).status_code == 409


def test_unpublished_or_missing_course_is_not_found(client, student_headers, make_course):
    draft = make_course(is_published=False)
    assert enroll(client, student_headers, draft.id).status_code == 404
    assert enroll(client, student_headers, 9999).status_code == 404


def test_no_seats_left(client, make_user, make_course):
    course = make_course(seats=1)
    make_user("a@example.com")
    make_user("b@example.com")
    assert enroll(client, auth_headers(client, "a@example.com"), course.id).status_code == 201
    response = enroll(client, auth_headers(client, "b@example.com"), course.id)
    assert response.status_code == 409
    assert "no seats" in response.json()["detail"]


def test_expired_reservation_frees_the_seat(client, db, make_user, make_course):
    course = make_course(seats=1)
    make_user("a@example.com")
    make_user("b@example.com")
    enroll(client, auth_headers(client, "a@example.com"), course.id)

    pending = db.query(Enrollment).one()
    pending.reserved_at = utcnow() - timedelta(minutes=31)
    db.commit()

    assert enroll(client, auth_headers(client, "b@example.com"), course.id).status_code == 201


def test_cancel_pending_and_enroll_again(client, student_headers, make_course):
    course = make_course()
    enrollment = enroll(client, student_headers, course.id).json()
    cancelled = client.post(f"/enrollments/{enrollment['id']}/cancel", headers=student_headers)
    assert cancelled.json()["status"] == "cancelled"

    again = enroll(client, student_headers, course.id)
    assert again.status_code == 201
    assert again.json()["id"] == enrollment["id"]
    assert again.json()["status"] == "pending_payment"


def test_active_enrollment_cannot_be_cancelled(client, student_headers, make_course):
    course = make_course(price_cents=0)
    enrollment = enroll(client, student_headers, course.id).json()
    response = client.post(f"/enrollments/{enrollment['id']}/cancel", headers=student_headers)
    assert response.status_code == 409


def test_students_only_see_their_own_enrollments(client, make_user, make_course):
    course = make_course()
    make_user("a@example.com")
    make_user("b@example.com")
    a, b = auth_headers(client, "a@example.com"), auth_headers(client, "b@example.com")
    enrollment = enroll(client, a, course.id).json()

    assert len(client.get("/enrollments/me", headers=a).json()) == 1
    assert client.get("/enrollments/me", headers=b).json() == []
    assert client.post(f"/enrollments/{enrollment['id']}/cancel", headers=b).status_code == 404


def test_enrolling_requires_login(client, make_course):
    course = make_course()
    assert client.post("/enrollments", json={"course_id": course.id}).status_code == 401


def test_admin_can_filter_enrollments(client, admin_headers, student_headers, make_course):
    paid, free = make_course(), make_course(price_cents=0)
    enroll(client, student_headers, paid.id)
    enroll(client, student_headers, free.id)

    everything = client.get("/admin/enrollments", headers=admin_headers).json()
    assert everything["total"] == 2
    active = client.get(
        "/admin/enrollments", params={"status": "active"}, headers=admin_headers
    ).json()
    assert active["total"] == 1
    assert active["items"][0]["course"]["id"] == free.id
    assert active["items"][0]["student"]["email"] == "student@example.com"
    assert active["items"][0]["status"] == EnrollmentStatus.ACTIVE
