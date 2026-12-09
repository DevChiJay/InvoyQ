"""Live check against Paystack's TEST mode. Excluded by default; run with ``pytest -m paystack_live``.

Skipped unless PAYSTACK_SECRET_KEY (backend/.env, via settings) starts with ``sk_test_`` and
PAYSTACK_PLAN_CODE_NGN is set. The key is never printed.
"""
import pytest

from app.api.v1.payments import get_paystack_client
from app.core.config import settings
from app.db.indexes import create_all_indexes
from app.main import app
from app.repositories.user_repository import UserRepository
from app.services.paystack import PaystackClient, PaystackError
from app.services.plans import is_pro_active

pytestmark = [
    pytest.mark.paystack_live,
    pytest.mark.skipif(
        not (settings.PAYSTACK_SECRET_KEY or "").startswith("sk_test_"),
        reason="needs an sk_test_ PAYSTACK_SECRET_KEY",
    ),
    pytest.mark.skipif(not settings.PAYSTACK_PLAN_CODE_NGN, reason="needs PAYSTACK_PLAN_CODE_NGN"),
]

BROWSER = {"User-Agent": "Mozilla/5.0 (integration test)"}


def _assert_test_key():
    # Checked again right before any network call. Assert on a boolean so a failure can never
    # show the key in pytest's assertion rewrite.
    is_test = (settings.PAYSTACK_SECRET_KEY or "").startswith("sk_test_")
    assert is_test, "refusing: not a Paystack test key"


@pytest.fixture
async def live(db, app_client, monkeypatch):
    _assert_test_key()
    monkeypatch.setattr(settings, "PAYMENTS_ENABLED", True)
    await create_all_indexes(db)
    app.dependency_overrides[get_paystack_client] = (
        lambda: PaystackClient(settings.PAYSTACK_SECRET_KEY, settings.PAYSTACK_BASE_URL)
    )


async def test_initialize_returns_authorization_url(live, db, app_client, make_user, as_user):
    user = as_user(await make_user(email="paystack-live-test@example.com"))
    _assert_test_key()
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 200, resp.status_code
    body = resp.json()
    assert body["authorization_url"].startswith("https://")
    assert body["reference"].startswith("inq_")
    attempt = await db.payment_attempts.find_one({"reference": body["reference"]})
    assert attempt["user_id"] == user.id


async def test_verify_unknown_reference_fails_cleanly(live, db, app_client, make_user, as_user):
    _assert_test_key()
    client = PaystackClient(settings.PAYSTACK_SECRET_KEY, settings.PAYSTACK_BASE_URL)
    with pytest.raises(PaystackError) as info:
        await client.verify("inq_does_not_exist_0000")
    leaked = (settings.PAYSTACK_SECRET_KEY or "") in str(info.value)
    assert not leaked, "secret key leaked"

    user = as_user(await make_user(email="paystack-live-verify@example.com"))
    await db.payment_attempts.insert_one({"reference": "inq_does_not_exist_0000", "user_id": user.id,
                                          "status": "initialized"})
    resp = await app_client.get("/v1/payments/verify/inq_does_not_exist_0000", headers=BROWSER)
    assert resp.status_code == 502
    assert not is_pro_active(await UserRepository(db).get_by_id(user.id))
