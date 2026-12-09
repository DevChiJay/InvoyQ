"""POST /v1/payments/webhook/paystack: signature first, then hand off to a background task."""

import asyncio
import hashlib
import hmac
import json
from datetime import datetime

import pytest
from fastapi import BackgroundTasks

import app.api.v1.payments as payments_module
from app.core.config import settings
from app.db.indexes import create_all_indexes
from app.repositories.user_repository import UserRepository
from app.services.plans import is_pro_active

SECRET = "sk_test_webhook_secret_for_tests"
PLAN = "PLN_test_pro_ngn"
URL = "/v1/payments/webhook/paystack"


@pytest.fixture(autouse=True)
def _keys(monkeypatch):
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", SECRET)
    monkeypatch.setattr(settings, "PAYSTACK_PLAN_CODE_NGN", PLAN)
    monkeypatch.setattr(settings, "PRO_PRICE_NGN_KOBO", 1500000)


@pytest.fixture
async def indexed(db):
    await create_all_indexes(db)
    return db


def sign(body: bytes, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()


def charge_event(email, id=5001):
    return {
        "event": "charge.success",
        "data": {
            "id": id,
            "reference": f"inq_{id}",
            "status": "success",
            "amount": 1500000,
            "currency": "NGN",
            "paid_at": datetime.utcnow().isoformat() + "Z",
            "plan": {"plan_code": PLAN},
            "customer": {"email": email, "customer_code": "CUS_9"},
            "metadata": {},
        },
    }


async def post(app_client, body: bytes, signature=None):
    headers = {"Content-Type": "application/json"}
    if signature is not None:
        headers["x-paystack-signature"] = signature
    return await app_client.post(URL, content=body, headers=headers)


async def collection_counts(db):
    return {name: await db[name].count_documents({}) for name in await db.list_collection_names()}


@pytest.mark.parametrize("signature", [None, "", "deadbeef", sign(b"{}", "sk_test_other")])
async def test_bad_or_missing_signature_is_401_and_writes_nothing(indexed, app_client, make_user, signature):
    user = await make_user()
    before = await collection_counts(indexed)
    body = json.dumps(charge_event(user.email)).encode()
    resp = await post(app_client, body, signature)
    assert resp.status_code == 401
    assert await collection_counts(indexed) == before
    assert not is_pro_active(await UserRepository(indexed).get_by_id(user.id))


async def test_no_secret_configured_is_401(monkeypatch, indexed, app_client, make_user):
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", None)
    user = await make_user()
    body = json.dumps(charge_event(user.email)).encode()
    resp = await post(app_client, body, sign(body))
    assert resp.status_code == 401
    assert await indexed.paystack_events.count_documents({}) == 0


async def test_tampered_body_with_old_signature_is_401(indexed, app_client, make_user):
    user = await make_user()
    original = json.dumps(charge_event(user.email)).encode()
    signature = sign(original)
    tampered = original.replace(b"1500000", b"1500001")
    resp = await post(app_client, tampered, signature)
    assert resp.status_code == 401
    assert await indexed.paystack_events.count_documents({}) == 0


async def test_valid_signature_is_200_and_event_stored_and_applied(indexed, app_client, make_user):
    user = await make_user()
    body = json.dumps(charge_event(user.email)).encode()
    resp = await post(app_client, body, sign(body))
    assert resp.status_code == 200
    event = await indexed.paystack_events.find_one({"key": "charge.success:5001"})
    assert event and event["processed_at"]
    assert is_pro_active(await UserRepository(indexed).get_by_id(user.id))


async def test_replay_is_200_and_processed_once(indexed, app_client, make_user, monkeypatch):
    user = await make_user()
    body = json.dumps(charge_event(user.email)).encode()
    assert (await post(app_client, body, sign(body))).status_code == 200
    end = (await UserRepository(indexed).get_by_id(user.id)).subscription_end_date

    calls = []
    real = payments_module.SubscriptionService.apply_event

    async def spy(self, event):
        calls.append(event)
        return await real(self, event)

    monkeypatch.setattr(payments_module.SubscriptionService, "apply_event", spy)
    for _ in range(2):
        assert (await post(app_client, body, sign(body))).status_code == 200
    # Already-processed duplicates are answered without scheduling any processing.
    assert calls == []
    assert await indexed.paystack_events.count_documents({}) == 1
    assert (await UserRepository(indexed).get_by_id(user.id)).subscription_end_date == end


async def test_bad_json_with_valid_signature_is_400(indexed, app_client):
    body = b"{not json"
    resp = await post(app_client, body, sign(body))
    assert resp.status_code == 400
    assert await indexed.paystack_events.count_documents({}) == 0


async def test_webhook_needs_no_auth_and_works_with_payments_disabled(monkeypatch, indexed, app_client, make_user):
    monkeypatch.setattr(settings, "PAYMENTS_ENABLED", False)
    user = await make_user()
    body = json.dumps(charge_event(user.email, id=7)).encode()
    resp = await post(app_client, body, sign(body))
    assert resp.status_code == 200


async def test_webhook_response_does_not_wait_on_processing(indexed, monkeypatch):
    """The handler only schedules work; processing runs after the response is sent."""
    started = asyncio.Event()

    async def slow_apply(self, event):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(payments_module.SubscriptionService, "apply_event", slow_apply)
    raw = json.dumps({"event": "charge.success", "data": {"id": 1}}).encode()

    class FakeRequest:
        headers = {"x-paystack-signature": sign(raw)}

        async def body(self):
            return raw

    tasks = BackgroundTasks()
    resp = await asyncio.wait_for(
        payments_module.paystack_webhook(FakeRequest(), tasks, indexed), timeout=2
    )
    assert resp == {"status": "ok"}
    assert len(tasks.tasks) == 1
    assert not started.is_set()


async def test_background_failure_is_logged_without_body(indexed, monkeypatch, caplog):
    async def boom(self, event):
        raise RuntimeError("customer@example.com secret stuff")

    monkeypatch.setattr(payments_module.SubscriptionService, "apply_event", boom)
    await payments_module.process_paystack_event(indexed, {"event": "charge.success", "data": {"id": 42}})
    text = caplog.text
    assert "charge.success" in text
    assert "customer@example.com" not in text


async def test_failed_processing_is_kept_for_replay(indexed, make_user, monkeypatch):
    user = await make_user()

    async def broken(self, data):
        raise RuntimeError("boom")

    monkeypatch.setattr(payments_module.SubscriptionService, "_on_charge_success", broken)
    event = charge_event(user.email, id=777)
    await payments_module.process_paystack_event(indexed, event)

    assert await indexed.paystack_events.count_documents({"key": "charge.success:777"}) == 0
    row = await indexed.paystack_events_failed.find_one({"key": "charge.success:777"})
    assert row["event"] == "charge.success"
    assert row["data"]["id"] == 777
    assert row["error_type"] == "RuntimeError"
    assert isinstance(row["created_at"], datetime)


async def test_replay_script_loads_failed_event_by_key(indexed, monkeypatch):
    from scripts import replay_paystack_event as replay
    from tests.conftest import TEST_DB_NAME

    monkeypatch.setattr(settings, "MONGODB_DB_NAME", TEST_DB_NAME)
    event = charge_event("someone@example.com", id=888)
    await indexed.paystack_events_failed.insert_one({
        "key": "charge.success:888", "event": "charge.success", "data": event["data"],
        "error_type": "RuntimeError", "created_at": datetime.utcnow(),
    })
    body, row_id = replay._load_failed("charge.success:888")
    assert json.loads(body) == event
    assert row_id is not None
    replay._mark_replayed(row_id)
    assert replay._load_failed("charge.success:888") == (None, None)


async def test_apply_failed_event_script_dry_run_then_apply(indexed, make_user):
    from scripts import apply_failed_paystack_event as script

    user = await make_user()
    event = charge_event(user.email, id=999)
    await indexed.paystack_events_failed.insert_one({
        "key": "charge.success:999", "event": "charge.success", "data": event["data"],
        "error_type": "RuntimeError", "created_at": datetime.utcnow(),
    })
    repo = UserRepository(indexed)

    info = await script.run(indexed, "charge.success:999")
    assert info == {"event": "charge.success", "key": "charge.success:999", "user_id": user.id, "applied": False}
    assert not is_pro_active(await repo.get_by_id(user.id))
    assert await indexed.paystack_events.count_documents({}) == 0
    assert (await indexed.paystack_events_failed.find_one({})).get("resolved_at") is None

    info = await script.run(indexed, "charge.success:999", apply=True)
    assert info["applied"] is True
    assert is_pro_active(await repo.get_by_id(user.id))
    row = await indexed.paystack_events_failed.find_one({})
    assert isinstance(row["resolved_at"], datetime)
    assert await script.run(indexed, "charge.success:999") is None
