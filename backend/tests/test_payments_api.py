"""Payments HTTP API: subscribe, verify on return, subscription summary, cancel, update card."""

from datetime import datetime, timedelta

import pytest

from app.api.v1.payments import get_paystack_client
from app.core.config import settings
from app.db.indexes import create_all_indexes
from app.main import app
from app.repositories.user_repository import UserRepository
from app.services.paystack import PaystackError
from app.services.plans import is_pro_active

PLAN = "PLN_test_pro_ngn"
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh) Chrome/120"}


class FakePaystack:
    def __init__(self):
        self.calls = []
        self.verify_data = {}
        self.fail = None  # method name that raises PaystackError

    def _maybe_fail(self, name):
        if self.fail == name:
            raise PaystackError(f"Paystack {name} failed: HTTP 400", status_code=400)

    async def initialize(self, email, plan_code, reference, callback_url, metadata=None):
        self.calls.append(("initialize", dict(email=email, plan_code=plan_code, reference=reference,
                                              callback_url=callback_url, metadata=metadata)))
        self._maybe_fail("initialize")
        return {"authorization_url": f"https://checkout.paystack.test/{reference}", "reference": reference}

    async def verify(self, reference):
        self.calls.append(("verify", reference))
        self._maybe_fail("verify")
        return {"reference": reference, **self.verify_data}

    async def disable_subscription(self, code, email_token):
        self.calls.append(("disable_subscription", code, email_token))
        self._maybe_fail("disable_subscription")

    async def manage_link(self, code):
        self.calls.append(("manage_link", code))
        self._maybe_fail("manage_link")
        return f"https://paystack.test/manage/{code}"


@pytest.fixture(autouse=True)
def _payments_on(monkeypatch):
    monkeypatch.setattr(settings, "PAYMENTS_ENABLED", True)
    monkeypatch.setattr(settings, "PAYSTACK_PLAN_CODE_NGN", PLAN)
    monkeypatch.setattr(settings, "PRO_PRICE_NGN_KOBO", 1500000)
    monkeypatch.setattr(settings, "PAYSTACK_CALLBACK_URL", "http://localhost:3000/dashboard/settings/billing/return")


@pytest.fixture
async def paystack(db, app_client):
    await create_all_indexes(db)
    fake = FakePaystack()
    app.dependency_overrides[get_paystack_client] = lambda: fake
    return fake


async def reload(db, user):
    return await UserRepository(db).get_by_id(user.id)


def success_data(user, **overrides):
    data = {
        "status": "success",
        "amount": 1500000,
        "currency": "NGN",
        "paid_at": datetime.utcnow().isoformat() + "Z",
        "plan": PLAN,
        "customer": {"email": user.email, "customer_code": "CUS_1"},
        "metadata": {"user_id": user.id, "purpose": "pro_subscription"},
    }
    data.update(overrides)
    return data


# --- subscribe -----------------------------------------------------------------

async def test_subscribe_returns_authorization_url_and_stores_attempt(db, app_client, paystack, make_user, as_user):
    user = as_user(await make_user())
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    ref = body["reference"]
    assert ref.startswith("inq_")
    assert body["authorization_url"].endswith(ref)

    _, call = paystack.calls[0]
    assert call["email"] == user.email
    assert call["plan_code"] == PLAN
    assert call["metadata"] == {"user_id": user.id, "purpose": "pro_subscription"}
    assert call["callback_url"] == "http://localhost:3000/dashboard/settings/billing/return"

    attempt = await db.payment_attempts.find_one({"reference": ref})
    assert attempt["user_id"] == user.id
    assert attempt["status"] == "initialized"
    assert isinstance(attempt["created_at"], datetime)


@pytest.mark.parametrize("headers", [
    {"X-Client-Platform": "ios", **BROWSER},
    {"X-Client-Platform": "android", **BROWSER},
    {"X-Client-Platform": "mobile"},
    {"User-Agent": "okhttp/4.9.2"},  # old app build without the header
])
async def test_subscribe_refused_for_app_platforms(db, app_client, paystack, make_user, as_user, headers):
    as_user(await make_user())
    resp = await app_client.post("/v1/payments/subscribe", headers=headers)
    assert resp.status_code == 403
    assert paystack.calls == []
    assert await db.payment_attempts.count_documents({}) == 0


async def test_subscribe_refused_when_already_active_pro(app_client, paystack, make_user, as_user):
    as_user(await make_user(is_pro=True, subscription_status="active",
                            subscription_end_date=datetime.utcnow() + timedelta(days=10)))
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 409
    assert paystack.calls == []


async def test_subscribe_allowed_when_cancelled_but_still_pro(app_client, paystack, make_user, as_user):
    as_user(await make_user(is_pro=True, subscription_status="cancelled",
                            subscription_end_date=datetime.utcnow() + timedelta(days=10)))
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 200


async def test_subscribe_paystack_error_is_502_and_marks_attempt(db, app_client, paystack, make_user, as_user):
    as_user(await make_user())
    paystack.fail = "initialize"
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 502
    attempt = await db.payment_attempts.find_one({})
    assert attempt["status"] == "failed"


@pytest.mark.parametrize("method,path", [
    ("post", "/v1/payments/subscribe"),
    ("get", "/v1/payments/verify/inq_x"),
    ("post", "/v1/payments/subscription/cancel"),
    ("get", "/v1/payments/subscription/update-card"),
])
async def test_disabled_payments_return_503(monkeypatch, app_client, make_user, as_user, method, path):
    monkeypatch.setattr(settings, "PAYMENTS_ENABLED", False)
    as_user(await make_user())
    resp = await getattr(app_client, method)(path, headers=BROWSER)
    assert resp.status_code == 503
    assert resp.json() == {"detail": "Payments are not available"}


# --- verify --------------------------------------------------------------------

async def _start(app_client):
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 200, resp.text
    return resp.json()["reference"]


async def test_verify_success_grants_pro(db, app_client, paystack, make_user, as_user):
    user = as_user(await make_user())
    ref = await _start(app_client)
    paystack.verify_data = success_data(user)
    resp = await app_client.get(f"/v1/payments/verify/{ref}?status=failed", headers=BROWSER)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["plan"] == "pro"
    assert body["status"] == "active"
    assert body["payment_status"] == "success"
    assert body["current_period_end"]
    assert body["cancel_at_period_end"] is False
    u = await reload(db, user)
    assert is_pro_active(u)
    assert (await db.payment_attempts.find_one({"reference": ref}))["status"] == "success"


async def test_verify_ignores_query_string_status(db, app_client, paystack, make_user, as_user):
    user = as_user(await make_user())
    ref = await _start(app_client)
    paystack.verify_data = success_data(user, status="failed")
    resp = await app_client.get(f"/v1/payments/verify/{ref}?status=success&trxref={ref}", headers=BROWSER)
    assert resp.status_code == 200
    assert resp.json()["payment_status"] == "failed"
    assert not is_pro_active(await reload(db, user))


async def test_verify_someone_elses_reference_is_404(db, app_client, paystack, make_user, as_user):
    owner = as_user(await make_user())
    ref = await _start(app_client)
    paystack.verify_data = success_data(owner)
    other = as_user(await make_user())
    resp = await app_client.get(f"/v1/payments/verify/{ref}", headers=BROWSER)
    assert resp.status_code == 404
    assert ("verify", ref) not in paystack.calls
    assert not is_pro_active(await reload(db, other))
    assert not is_pro_active(await reload(db, owner))


async def test_verify_unknown_reference_is_404(app_client, paystack, make_user, as_user):
    as_user(await make_user())
    resp = await app_client.get("/v1/payments/verify/inq_nope", headers=BROWSER)
    assert resp.status_code == 404


async def test_verify_abandoned_gives_no_pro(db, app_client, paystack, make_user, as_user):
    user = as_user(await make_user())
    ref = await _start(app_client)
    paystack.verify_data = success_data(user, status="abandoned")
    resp = await app_client.get(f"/v1/payments/verify/{ref}", headers=BROWSER)
    assert resp.status_code == 200
    assert resp.json()["payment_status"] == "failed"
    assert resp.json()["plan"] == "free"
    assert not is_pro_active(await reload(db, user))
    assert (await db.payment_attempts.find_one({"reference": ref}))["status"] == "abandoned"


@pytest.mark.parametrize("paystack_status", ["ongoing", "pending"])
async def test_verify_not_finished_is_202_pending(db, app_client, paystack, make_user, as_user, paystack_status):
    user = as_user(await make_user())
    ref = await _start(app_client)
    paystack.verify_data = success_data(user, status=paystack_status)
    resp = await app_client.get(f"/v1/payments/verify/{ref}", headers=BROWSER)
    assert resp.status_code == 202
    assert resp.json() == {"status": "pending"}
    assert not is_pro_active(await reload(db, user))


@pytest.mark.parametrize("overrides", [
    {"amount": 100000},
    {"currency": "USD"},
    {"plan": "PLN_other"},
])
async def test_verify_wrong_amount_currency_or_plan_gives_no_pro(db, app_client, paystack, make_user, as_user,
                                                                 overrides):
    user = as_user(await make_user())
    ref = await _start(app_client)
    paystack.verify_data = success_data(user, **overrides)
    resp = await app_client.get(f"/v1/payments/verify/{ref}", headers=BROWSER)
    assert resp.status_code == 200
    assert resp.json()["payment_status"] == "failed"
    assert not is_pro_active(await reload(db, user))


async def test_verify_paystack_error_is_502_no_pro(db, app_client, paystack, make_user, as_user):
    user = as_user(await make_user())
    ref = await _start(app_client)
    paystack.fail = "verify"
    resp = await app_client.get(f"/v1/payments/verify/{ref}", headers=BROWSER)
    assert resp.status_code == 502
    assert not is_pro_active(await reload(db, user))


async def test_verify_twice_does_not_double_extend(db, app_client, paystack, make_user, as_user):
    user = as_user(await make_user())
    ref = await _start(app_client)
    paystack.verify_data = success_data(user)
    await app_client.get(f"/v1/payments/verify/{ref}", headers=BROWSER)
    first = (await reload(db, user)).subscription_end_date
    await app_client.get(f"/v1/payments/verify/{ref}", headers=BROWSER)
    assert (await reload(db, user)).subscription_end_date == first


# --- subscription summary --------------------------------------------------------

async def test_subscription_summary_free(app_client, make_user, as_user):
    as_user(await make_user())
    resp = await app_client.get("/v1/payments/subscription")
    assert resp.status_code == 200
    assert resp.json() == {"plan": "free", "status": None, "current_period_end": None,
                           "next_charge_date": None, "cancel_at_period_end": False,
                           "has_open_subscription": False}


async def test_subscription_summary_active_and_cancelled(db, app_client, make_user, as_user):
    end = datetime.utcnow().replace(microsecond=0) + timedelta(days=20)
    user = as_user(await make_user(is_pro=True, subscription_status="active", subscription_end_date=end,
                                   subscription_provider="paystack", paystack_subscription_code="SUB_1"))
    body = (await app_client.get("/v1/payments/subscription")).json()
    assert body["plan"] == "pro" and body["status"] == "active"
    assert body["current_period_end"] == end.isoformat()
    # No stored Paystack date: the end date minus the one-day renewal buffer.
    assert body["next_charge_date"] == (end - timedelta(days=1)).isoformat()
    assert body["cancel_at_period_end"] is False

    await db.users.update_one({"email": user.email}, {"$set": {"subscription_status": "cancelled"}})
    as_user(await reload(db, user))
    body = (await app_client.get("/v1/payments/subscription")).json()
    assert body["plan"] == "pro" and body["status"] == "cancelled"
    assert body["next_charge_date"] is None
    assert body["cancel_at_period_end"] is True


async def test_subscription_summary_uses_paystack_next_payment_date(db, app_client, make_user, as_user):
    now = datetime.utcnow().replace(microsecond=0)
    end = now + timedelta(days=20)
    nxt = now + timedelta(days=19)
    user = as_user(await make_user(is_pro=True, subscription_status="active", subscription_end_date=end,
                                   subscription_provider="paystack", paystack_subscription_code="SUB_1",
                                   subscription_next_payment_date=nxt))
    body = (await app_client.get("/v1/payments/subscription")).json()
    assert body["next_charge_date"] == nxt.isoformat()
    assert body["current_period_end"] == end.isoformat()

    # Stale (already past, e.g. before a renewal) or beyond the end date: fall back to end - buffer.
    for stored in (now - timedelta(days=3), end + timedelta(days=5)):
        await db.users.update_one({"email": user.email}, {"$set": {"subscription_next_payment_date": stored}})
        as_user(await reload(db, user))
        body = (await app_client.get("/v1/payments/subscription")).json()
        assert body["next_charge_date"] == (end - timedelta(days=1)).isoformat()


async def test_subscription_summary_non_renewing_has_no_next_charge(db, app_client, make_user, as_user):
    now = datetime.utcnow().replace(microsecond=0)
    as_user(await make_user(is_pro=True, subscription_status="non-renewing",
                            subscription_end_date=now + timedelta(days=10),
                            subscription_provider="paystack", paystack_subscription_code="SUB_1",
                            subscription_next_payment_date=now + timedelta(days=9)))
    body = (await app_client.get("/v1/payments/subscription")).json()
    assert body["next_charge_date"] is None
    assert body["cancel_at_period_end"] is True


async def test_subscription_summary_lapsed_is_free(app_client, make_user, as_user):
    as_user(await make_user(is_pro=True, subscription_status="cancelled",
                            subscription_end_date=datetime.utcnow() - timedelta(days=1)))
    body = (await app_client.get("/v1/payments/subscription")).json()
    assert body["plan"] == "free"
    assert body["cancel_at_period_end"] is False


async def test_subscription_summary_requires_auth(app_client):
    resp = await app_client.get("/v1/payments/subscription")
    assert resp.status_code == 401


# --- cancel ----------------------------------------------------------------------

async def test_cancel_disables_and_keeps_period_end(db, app_client, paystack, make_user, as_user):
    end = datetime.utcnow().replace(microsecond=0) + timedelta(days=20)
    user = as_user(await make_user(is_pro=True, subscription_status="active", subscription_end_date=end,
                                   paystack_subscription_code="SUB_1", paystack_email_token="tok_1"))
    resp = await app_client.post("/v1/payments/subscription/cancel", headers=BROWSER)
    assert resp.status_code == 200, resp.text
    assert ("disable_subscription", "SUB_1", "tok_1") in paystack.calls
    body = resp.json()
    assert body["status"] == "cancelled" and body["plan"] == "pro" and body["cancel_at_period_end"] is True
    u = await reload(db, user)
    assert u.subscription_status == "cancelled"
    assert u.subscription_end_date == end
    assert is_pro_active(u)


async def test_cancel_then_late_disable_webhook_is_noop(db, app_client, paystack, make_user, as_user):
    from app.services.subscriptions import SubscriptionService

    end = datetime.utcnow().replace(microsecond=0) + timedelta(days=20)
    user = as_user(await make_user(is_pro=True, subscription_status="active", subscription_end_date=end,
                                   paystack_subscription_code="SUB_1", paystack_email_token="tok_1",
                                   paystack_customer_code="CUS_1"))
    await app_client.post("/v1/payments/subscription/cancel", headers=BROWSER)
    await SubscriptionService(db).apply_event({"event": "subscription.disable", "data": {
        "subscription_code": "SUB_1", "status": "complete",
        "customer": {"email": user.email, "customer_code": "CUS_1"}}})
    u = await reload(db, user)
    assert u.subscription_status == "cancelled"
    assert u.subscription_end_date == end
    assert is_pro_active(u)


async def test_cancel_without_subscription_is_409(app_client, paystack, make_user, as_user):
    as_user(await make_user())
    resp = await app_client.post("/v1/payments/subscription/cancel", headers=BROWSER)
    assert resp.status_code == 409
    assert paystack.calls == []


async def test_cancel_paystack_error_is_502_and_status_unchanged(db, app_client, paystack, make_user, as_user):
    user = as_user(await make_user(is_pro=True, subscription_status="active",
                                   subscription_end_date=datetime.utcnow() + timedelta(days=5),
                                   paystack_subscription_code="SUB_1", paystack_email_token="tok_1"))
    paystack.fail = "disable_subscription"
    resp = await app_client.post("/v1/payments/subscription/cancel", headers=BROWSER)
    assert resp.status_code == 502
    assert (await reload(db, user)).subscription_status == "active"


async def test_summary_flags_open_subscription_for_lapsed_attention_user(db, app_client, make_user, as_user):
    past = datetime.utcnow() - timedelta(days=2)
    as_user(await make_user(is_pro=True, subscription_status="attention", subscription_end_date=past,
                            subscription_provider="paystack", paystack_subscription_code="SUB_1"))
    body = (await app_client.get("/v1/payments/subscription")).json()
    assert body["plan"] == "free" and body["status"] == "attention"
    assert body["has_open_subscription"] is True


async def test_summary_has_no_open_subscription_for_lapsed_admin_grant(db, app_client, make_user, as_user):
    past = datetime.utcnow() - timedelta(days=2)
    as_user(await make_user(is_pro=True, subscription_status="active", subscription_end_date=past,
                            subscription_provider="admin"))
    body = (await app_client.get("/v1/payments/subscription")).json()
    assert body["plan"] == "free" and body["has_open_subscription"] is False


async def test_summary_cancelled_subscription_is_not_open(db, app_client, make_user, as_user):
    past = datetime.utcnow() - timedelta(days=2)
    as_user(await make_user(is_pro=True, subscription_status="cancelled", subscription_end_date=past,
                            subscription_provider="paystack", paystack_subscription_code="SUB_1"))
    assert (await app_client.get("/v1/payments/subscription")).json()["has_open_subscription"] is False


async def test_lapsed_attention_user_cannot_subscribe_but_can_update_card(db, app_client, paystack, make_user, as_user):
    past = datetime.utcnow() - timedelta(days=2)
    as_user(await make_user(is_pro=True, subscription_status="attention", subscription_end_date=past,
                            subscription_provider="paystack", paystack_subscription_code="SUB_1"))
    assert (await app_client.post("/v1/payments/subscribe", headers=BROWSER)).status_code == 409
    resp = await app_client.get("/v1/payments/subscription/update-card", headers=BROWSER)
    assert resp.status_code == 200
    assert resp.json() == {"url": "https://paystack.test/manage/SUB_1"}


# --- update card -----------------------------------------------------------------

async def test_update_card_returns_manage_link(app_client, paystack, make_user, as_user):
    as_user(await make_user(paystack_subscription_code="SUB_1"))
    resp = await app_client.get("/v1/payments/subscription/update-card", headers=BROWSER)
    assert resp.status_code == 200
    assert resp.json() == {"url": "https://paystack.test/manage/SUB_1"}


async def test_update_card_without_subscription_is_409(app_client, paystack, make_user, as_user):
    as_user(await make_user())
    resp = await app_client.get("/v1/payments/subscription/update-card", headers=BROWSER)
    assert resp.status_code == 409


async def test_update_card_refused_for_app_platforms(app_client, paystack, make_user, as_user):
    as_user(await make_user(paystack_subscription_code="SUB_1"))
    resp = await app_client.get("/v1/payments/subscription/update-card", headers={"X-Client-Platform": "ios"})
    assert resp.status_code == 403
    assert paystack.calls == []


# --- review fixes: no second subscription / checkout --------------------------------

@pytest.mark.parametrize("sub_status,end_delta", [
    ("attention", timedelta(days=5)),
    ("active", timedelta(days=-3)),   # lapsed end date, but Paystack still holds an active subscription
    ("attention", timedelta(days=-3)),
])
async def test_subscribe_409_with_live_paystack_subscription(app_client, paystack, make_user, as_user,
                                                             sub_status, end_delta):
    as_user(await make_user(is_pro=True, subscription_status=sub_status,
                            subscription_end_date=datetime.utcnow() + end_delta,
                            paystack_subscription_code="SUB_1", paystack_email_token="tok_1"))
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 409
    assert "card" in resp.json()["detail"].lower()
    assert paystack.calls == []


@pytest.mark.parametrize("sub_status", ["cancelled", "non-renewing"])
async def test_subscribe_allowed_when_subscription_will_not_renew(app_client, paystack, make_user, as_user,
                                                                  sub_status):
    as_user(await make_user(is_pro=True, subscription_status=sub_status,
                            subscription_end_date=datetime.utcnow() + timedelta(days=5),
                            paystack_subscription_code="SUB_1", paystack_email_token="tok_1"))
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 200
    assert len(paystack.calls) == 1


async def test_second_subscribe_reuses_recent_checkout(db, app_client, paystack, make_user, as_user):
    as_user(await make_user())
    first = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert first.status_code == 200
    second = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert second.status_code == 409
    body = second.json()
    assert body["authorization_url"] == first.json()["authorization_url"]
    assert body["reference"] == first.json()["reference"]
    assert [c for c in paystack.calls if c[0] == "initialize"].__len__() == 1
    assert await db.payment_attempts.count_documents({}) == 1


async def test_old_checkout_does_not_block_new_one(db, app_client, paystack, make_user, as_user):
    as_user(await make_user())
    ref = (await app_client.post("/v1/payments/subscribe", headers=BROWSER)).json()["reference"]
    await db.payment_attempts.update_one({"reference": ref},
                                         {"$set": {"created_at": datetime.utcnow() - timedelta(minutes=11)}})
    resp = await app_client.post("/v1/payments/subscribe", headers=BROWSER)
    assert resp.status_code == 200
    assert resp.json()["reference"] != ref
