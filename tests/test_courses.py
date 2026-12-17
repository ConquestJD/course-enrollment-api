NEW_COURSE = {
    "slug": "advanced-suturing",
    "title": "Advanced Suturing",
    "description": "Complex closures",
    "price_cents": 50000,
    "seats": 15,
    "is_published": True,
}


def test_public_list_shows_only_published_courses(client, make_course):
    make_course(slug="visible")
    make_course(slug="draft", is_published=False)
    body = client.get("/courses").json()
    assert [c["slug"] for c in body["items"]] == ["visible"]
    assert body["total"] == 1


def test_list_is_paginated_and_searchable(client, make_course):
    for i in range(5):
        make_course(title=f"Laparoscopy level {i}")
    make_course(title="Suturing basics")
    page = client.get("/courses", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 6 and len(page["items"]) == 2
    found = client.get("/courses", params={"q": "sutur"}).json()
    assert [c["title"] for c in found["items"]] == ["Suturing basics"]


def test_get_course_by_slug_hides_drafts(client, make_course):
    make_course(slug="draft", is_published=False)
    make_course(slug="live")
    assert client.get("/courses/draft").status_code == 404
    assert client.get("/courses/live").json()["seats_left"] == 10


def test_admin_creates_and_updates_a_course(client, admin_headers):
    created = client.post("/admin/courses", json=NEW_COURSE, headers=admin_headers)
    assert created.status_code == 201
    course = created.json()
    assert course["seats_left"] == 15 and course["currency"] == "PEN"

    updated = client.patch(
        f"/admin/courses/{course['id']}", json={"price_cents": 45000}, headers=admin_headers
    )
    assert updated.status_code == 200
    assert updated.json()["price_cents"] == 45000
    assert updated.json()["title"] == "Advanced Suturing"


def test_admin_list_includes_drafts(client, admin_headers, make_course):
    make_course(is_published=False)
    assert client.get("/admin/courses", headers=admin_headers).json()["total"] == 1


def test_duplicate_slug_is_rejected(client, admin_headers, make_course):
    make_course(slug="advanced-suturing")
    response = client.post("/admin/courses", json=NEW_COURSE, headers=admin_headers)
    assert response.status_code == 409


def test_invalid_slug_and_negative_price_are_rejected(client, admin_headers):
    bad = {**NEW_COURSE, "slug": "Not A Slug", "price_cents": -1}
    assert client.post("/admin/courses", json=bad, headers=admin_headers).status_code == 422


def test_students_cannot_manage_courses(client, student_headers):
    response = client.post("/admin/courses", json=NEW_COURSE, headers=student_headers)
    assert response.status_code == 403


def test_seats_left_counts_reservations(client, student_headers, make_course):
    course = make_course(seats=3)
    client.post("/enrollments", json={"course_id": course.id}, headers=student_headers)
    assert client.get(f"/courses/{course.slug}").json()["seats_left"] == 2
