import re
from secrets import token_urlsafe

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hasher
from app.main import create_app
from app.models import User, UserSettings
from app.services.token_service import TAB_HEADER

ORIGIN = "http://localhost:5174"
BASE = "http://localhost:8001/api/v1/"
HEADERS = {"Origin": ORIGIN, "X-FinTrack-CSRF": "1"}
PASSWORD = token_urlsafe(24) + " ₹"
EMAIL = "reader@example.com"
REGISTRATION = dict(
    full_name="Test Reader", email=EMAIL, password=PASSWORD, confirm_password=PASSWORD
)


def test_app(engine, **options):
    return create_app(
        Settings(
            _env_file=None,
            app_env="test",
            database_url=engine.url.render_as_string(hide_password=False),
            jwt_secret_key=token_urlsafe(48),
            upstash_redis_rest_url=None,
            upstash_redis_rest_token=None,
            smtp_host=None,
            smtp_username=None,
            smtp_password=None,
            smtp_from_email=None,
            google_redirect_uri=None,
            **(
                {
                    "google_client_id": None,
                    "google_client_secret": None,
                    "cors_origins": [ORIGIN],
                    "frontend_url": ORIGIN,
                    "backend_url": "http://localhost:8001",
                }
                | options
            ),
        )
    )


def client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE, headers=HEADERS)


def link(app, index=-1):
    message = app.state.mail.outbox[index]
    text = message.get_body(preferencelist=("plain",)).get_content()
    match = re.search(r"#token=([\w-]+)", text)
    assert match and ORIGIN in text and PASSWORD not in text
    assert match[1] in message.get_body(preferencelist=("html",)).get_content()
    return match[1]


def account(engine, **changes):
    with Session(engine) as db, db.begin():
        user = User(
            **(
                dict(
                    full_name="Test Reader",
                    email=EMAIL,
                    password_hash=hasher.hash(PASSWORD),
                    is_verified=True,
                    settings=UserSettings(),
                )
                | changes
            )
        )
        db.add(user)
        db.flush()
        return user.id


async def login(c, **changes):
    response = await c.post("auth/login", json=dict(email=EMAIL, password=PASSWORD) | changes)
    assert response.status_code == 200
    c.headers["Authorization"] = "Bearer " + response.json()["access_token"]
    c.headers[TAB_HEADER] = response.headers[TAB_HEADER]
    return response


def get_user(db):
    return db.scalar(select(User).where(User.email == EMAIL))
