"""Small admin CLI.

python -m app.cli create-admin --email admin@example.com --name "Admin"
python -m app.cli seed-demo
"""

import argparse
import getpass
import os
from datetime import date, timedelta

from sqlalchemy import select

from app.core.security import hash_password
from app.db import SessionLocal
from app.models import Course, Role, User

DEMO_COURSES = [
    {
        "slug": "basic-suturing-workshop",
        "title": "Basic Suturing Workshop",
        "description": "Hands-on workshop on knots and basic suturing techniques.",
        "price_cents": 35000,
        "seats": 20,
        "days": 21,
    },
    {
        "slug": "intro-laparoscopic-skills",
        "title": "Introduction to Laparoscopic Skills",
        "description": "Simulator training for camera navigation, grasping and cutting.",
        "price_cents": 90000,
        "seats": 12,
        "days": 45,
    },
    {
        "slug": "free-orientation-webinar",
        "title": "Free Orientation Webinar",
        "description": "Meet the instructors and learn how the training program works.",
        "price_cents": 0,
        "seats": 200,
        "days": 7,
    },
]


def create_admin(email: str, name: str) -> None:
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    if len(password) < 8:
        raise SystemExit("The password needs at least 8 characters")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            user = User(email=email.lower(), full_name=name, password_hash="")
            db.add(user)
        user.role = Role.ADMIN
        user.password_hash = hash_password(password)
        db.commit()
    print(f"Admin ready: {email.lower()}")


def seed_demo() -> None:
    with SessionLocal() as db:
        for item in DEMO_COURSES:
            if db.scalar(select(Course.id).where(Course.slug == item["slug"])):
                continue
            data = {k: v for k, v in item.items() if k != "days"}
            db.add(
                Course(
                    **data,
                    currency="PEN",
                    is_published=True,
                    starts_on=date.today() + timedelta(days=item["days"]),
                )
            )
        db.commit()
    print(f"Demo courses ready ({len(DEMO_COURSES)})")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="Create or promote an admin user")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", default="Administrator")
    sub.add_parser("seed-demo", help="Insert demo courses")
    args = parser.parse_args()

    if args.command == "create-admin":
        create_admin(args.email, args.name)
    else:
        seed_demo()


if __name__ == "__main__":
    main()
