from tests.conftest import PASSWORD, auth_headers


def register(client, email="ana@example.com", password=PASSWORD):
    return client.post(
        "/auth/register", json={"email": email, "full_name": "Ana Torres", "password": password}
    )


def test_register_creates_a_student(client):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "ana@example.com"
    assert body["role"] == "student"
    assert "password" not in body and "password_hash" not in body


def test_register_rejects_duplicate_email_case_insensitively(client):
    register(client, "ana@example.com")
    response = register(client, "ANA@Example.com")
    assert response.status_code == 409


def test_register_validates_password_length(client):
    assert register(client, password="short").status_code == 422


def test_login_returns_a_bearer_token(client):
    register(client)
    response = client.post("/auth/login", json={"email": "ana@example.com", "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0


def test_login_with_wrong_password_fails(client):
    register(client)
    response = client.post("/auth/login", json={"email": "ana@example.com", "password": "nope1234"})
    assert response.status_code == 401


def test_oauth2_form_login_for_swagger(client):
    register(client)
    response = client.post(
        "/auth/token", data={"username": "ana@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200


def test_me_requires_a_valid_token(client):
    assert client.get("/auth/me").status_code == 401
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert client.get("/auth/me", headers=bad).status_code == 401


def test_me_returns_the_current_user(client):
    register(client)
    response = client.get("/auth/me", headers=auth_headers(client, "ana@example.com"))
    assert response.status_code == 200
    assert response.json()["email"] == "ana@example.com"


def test_inactive_user_cannot_use_its_token(client, db, make_user):
    user = make_user("gone@example.com")
    headers = auth_headers(client, "gone@example.com")
    user.is_active = False
    db.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401
