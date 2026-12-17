# Course Enrollment API

[![CI](https://github.com/ConquestJD/course-enrollment-api/actions/workflows/ci.yml/badge.svg)](https://github.com/ConquestJD/course-enrollment-api/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-8.4-4479A1?logo=mysql&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

REST API for selling courses online: students sign up, reserve a seat and pay with
**Izipay**; once the payment is confirmed the enrollment becomes active.

It is a clean, standalone rewrite of the enrollment and payment flow I built for
[LICEUM](https://neoweb.website/portafolio/liceum), a surgical training center in Peru.
No client code, credentials or data are included.

## Features

- **JWT authentication** with student and admin roles (bcrypt password hashing).
- **Course catalog** with search, pagination, drafts and free or paid courses.
- **Seat reservations**: enrolling holds a seat for 30 minutes while the student pays;
  expired reservations free the seat automatically. The course row is locked
  (`SELECT … FOR UPDATE`) so two students can't take the last seat at the same time.
- **Izipay payments** (Krypton REST API V4): the API creates a form token for the embedded
  payment form and confirms the payment through the server-to-server notification (IPN).
- **Safe payment notifications**: HMAC-SHA256 signature check with constant-time
  comparison, amount and currency check against the order, and idempotent processing
  (the gateway may send the same notification more than once).
- **Offline mode**: a `fake` provider speaks the same signed format, so the whole flow
  works locally without credentials.
- **Alembic migrations**, **Docker Compose** with MySQL 8.4 and **46 tests** that run
  on SQLite and on MySQL in CI.

## Payment flow

```mermaid
sequenceDiagram
    actor S as Student
    participant F as Frontend
    participant A as API
    participant I as Izipay

    S->>F: Choose a course
    F->>A: POST /enrollments
    A-->>F: 201 pending_payment (seat reserved)
    F->>A: POST /enrollments/{id}/checkout
    A->>I: CreatePayment (amount, orderId)
    I-->>A: formToken
    A-->>F: formToken + public key
    F->>I: Card data in the embedded form
    I->>A: IPN POST /payments/notifications (signed)
    A->>A: Verify HMAC, amount and currency
    A-->>I: 200 {"status": "paid"}
    F->>A: GET /enrollments/me
    A-->>F: status: active
```

## Endpoints

| Method | Path | Who | Description |
|---|---|---|---|
| `POST` | `/auth/register` | Public | Create a student account |
| `POST` | `/auth/login` | Public | Get a JWT (JSON body) |
| `POST` | `/auth/token` | Public | Get a JWT (OAuth2 form, used by Swagger) |
| `GET` | `/auth/me` | User | Current user |
| `GET` | `/courses` | Public | Published courses (`q`, `limit`, `offset`) |
| `GET` | `/courses/{slug}` | Public | Course detail with `seats_left` |
| `POST` | `/enrollments` | Student | Reserve a seat |
| `GET` | `/enrollments/me` | Student | My enrollments |
| `POST` | `/enrollments/{id}/checkout` | Student | Create a payment and get the form token |
| `POST` | `/enrollments/{id}/cancel` | Student | Cancel an enrollment pending payment |
| `POST` | `/payments/notifications` | Izipay | IPN endpoint (signed form) |
| `GET` | `/admin/courses` | Admin | All courses, drafts included |
| `POST` | `/admin/courses` | Admin | Create a course |
| `PATCH` | `/admin/courses/{id}` | Admin | Update a course |
| `GET` | `/admin/enrollments` | Admin | Enrollments, filter by `course_id` and `status` |
| `POST` | `/dev/payments/{order_id}/simulate` | Dev only | Finish a payment with the fake provider |

Interactive docs at `http://localhost:8000/docs`.

## Run it

### With Docker (API + MySQL)

```bash
docker compose up --build
docker compose exec api python -m app.cli seed-demo
docker compose exec -e ADMIN_PASSWORD=change-me-123 api python -m app.cli create-admin --email admin@example.com
```

### Locally (SQLite)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env
alembic upgrade head
python -m app.cli seed-demo
uvicorn app.main:app --reload
```

### Try the whole flow

```bash
API=http://localhost:8000
curl -X POST $API/auth/register -H "Content-Type: application/json" \
  -d '{"email":"ana@example.com","full_name":"Ana Torres","password":"s3cure-pass!"}'
TOKEN=$(curl -s -X POST $API/auth/login -H "Content-Type: application/json" \
  -d '{"email":"ana@example.com","password":"s3cure-pass!"}' | jq -r .access_token)

curl -X POST $API/enrollments -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"course_id": 2}'
ORDER=$(curl -s -X POST $API/enrollments/1/checkout -H "Authorization: Bearer $TOKEN" | jq -r .order_id)

curl -X POST $API/dev/payments/$ORDER/simulate      # fake provider only
curl $API/enrollments/me -H "Authorization: Bearer $TOKEN"   # status: active
```

## Izipay in test mode

1. In the Izipay back office, copy the **test** shop ID, password, public key and HMAC key.
2. Set them in `.env` with `PAYMENT_PROVIDER=izipay`.
3. Set the IPN URL to `https://<your-api>/payments/notifications` (use a tunnel such as
   ngrok while developing).
4. In the frontend, load the Izipay embedded form with the `public_key` and `form_token`
   returned by `/checkout`, and pay with one of Izipay's published test cards.

The IPN is signed with the shop password and the browser return with the HMAC key; both
are supported. Keys are read only from environment variables and never logged.

## Tests

```bash
pytest                                   # SQLite in memory
TEST_DATABASE_URL=mysql+pymysql://user:pass@localhost:3306/test_db pytest
ruff check . && ruff format --check .
```

CI runs lint and tests on Python 3.12 and 3.13, applies the migrations on MySQL 8.4 and
checks that they match the models, runs the tests on MySQL and builds the Docker image.

## Project structure

```text
app/
├── core/          settings (pydantic-settings) and security (JWT, bcrypt)
├── payments/      provider interface, Izipay client, fake provider, signature helpers
├── routers/       auth, courses, enrollments, payments, admin
├── services.py    business rules: seats, enrollments, checkout, notifications
├── models.py      SQLAlchemy 2.0 models
├── schemas.py     Pydantic v2 request and response models
└── cli.py         create-admin and seed-demo commands
migrations/        Alembic
tests/             pytest (API and Izipay client)
```

## Design notes

- **Business rules live in `services.py`**, not in the routers, so they are easy to test
  and reuse.
- **A paid order always wins**: if a payment is confirmed after the reservation expired
  or the student cancelled, the enrollment is still activated, because the money was
  already charged.
- **Amounts are integers in cents** to avoid floating-point errors.
- **One row per student and course** (unique constraint); cancelled or expired
  enrollments are reused when the student enrolls again.

## Author

**Juan Diego Huamán Monzón**, full-stack developer and founder of [NeoWeb](https://neoweb.website).
[LinkedIn](https://www.linkedin.com/in/juandiegohuaman/) · [GitHub](https://github.com/ConquestJD)

Licensed under the [MIT License](LICENSE).
