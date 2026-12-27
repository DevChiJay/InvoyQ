"""Minimal test fixtures: a real MongoDB (not mocked), a fresh database per test."""

import os

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from motor.motor_asyncio import AsyncIOMotorClient

from app.db.mongo import get_database
from app.dependencies.auth import get_current_user
from app.main import app
from app.repositories.user_repository import UserInDB, UserRepository

TEST_MONGODB_URI = "mongodb://localhost:27017"
# Override to run parts of the suite side by side (each run drops its own database)
TEST_DB_NAME = os.getenv("TEST_DB_NAME", "invoyq_growth_test")

# Arguments UserRepository.create_user accepts; any other field is written straight onto the document.
_CREATE_USER_ARGS = {
    "email", "full_name", "hashed_password", "oauth_provider", "oauth_provider_id",
    "avatar_url", "is_verified", "registration_source", "referral_source", "referral_source_other",
}


@pytest.fixture(scope="session")
async def mongo_client():
    client = AsyncIOMotorClient(TEST_MONGODB_URI)
    yield client
    client.close()


@pytest.fixture
async def db(mongo_client):
    await mongo_client.drop_database(TEST_DB_NAME)
    yield mongo_client[TEST_DB_NAME]


@pytest.fixture
async def app_client(db):
    app.dependency_overrides[get_database] = lambda: db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(db):
    """Insert a user via UserRepository and return it as UserInDB. Extra fields are set on the stored document."""
    counter = 0

    async def _make(**fields) -> UserInDB:
        nonlocal counter
        counter += 1
        create_args = {
            "email": f"user{counter}@example.com",
            "full_name": "Test User",
            "is_verified": True,
        }
        extra = {}
        for key, value in fields.items():
            (create_args if key in _CREATE_USER_ARGS else extra)[key] = value
        user = await UserRepository(db).create_user(**create_args)
        if extra:
            await db.users.update_one({"_id": ObjectId(user.id)}, {"$set": extra})
            user = await UserRepository(db).get_by_id(user.id)
        return user

    return _make


@pytest.fixture
def as_user():
    """Factory: `as_user(user)` makes requests authenticate as that user (cleared with app_client)."""

    def _as(user: UserInDB) -> UserInDB:
        app.dependency_overrides[get_current_user] = lambda: user
        return user

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


class _FakeSMTP:
    """Stands in for smtplib.SMTP / SMTP_SSL: records messages instead of sending them."""

    outbox: list = []
    connections: list = []  # (args, kwargs) of each SMTP connection

    def __init__(self, *args, **kwargs):
        type(self).connections.append((args, kwargs))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, *args):
        pass

    def send_message(self, msg):
        type(self).outbox.append(msg)


class _Outbox(list):
    connections: list


@pytest.fixture
def smtp_outbox(monkeypatch):
    """Patch SMTP in the email service; returns the list of sent email.message.Message objects
    (its `.connections` holds the (args, kwargs) each SMTP connection was opened with)."""
    import app.services.email as email_module

    outbox = _Outbox()
    outbox.connections = []
    fake = type("FakeSMTP", (_FakeSMTP,), {"outbox": outbox, "connections": outbox.connections})
    monkeypatch.setattr(email_module.smtplib, "SMTP", fake)
    monkeypatch.setattr(email_module.smtplib, "SMTP_SSL", fake)
    return outbox
