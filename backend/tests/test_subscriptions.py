"""Paystack subscription state: webhook signature, event handling and Pro grace."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta

import pytest

from app.core.config import settings
from app.db.indexes import create_all_indexes
from app.repositories.user_repository import UserRepository
from app.services.paystack import verify_signature
from app.services.plans import is_pro_active, limits_for
from app.services.subscriptions import SubscriptionService, add_one_month, parse_paystack_datetime

PLAN = "PLN_test_pro_ngn"
NOW = datetime(2026, 12, 2, 12, 0, 0)


@pytest.fixture(autouse=True)
def _plan_code(monkeypatch):
    monkeypatch.setattr(settings, "PAYSTACK_PLAN_CODE_NGN", PLAN)
    monkeypatch.setattr(settings, "PRO_PRICE_NGN_KOBO", 1500000)


@pytest.fixture
async def service(db):
    await create_all_indexes(db)
    return SubscriptionService(db, now=lambda: NOW)


async def reload(db, user):
    return await UserRepository(db).get_by_id(user.id)


def charge_success(email, *, id=1001, paid_at="2026-12-02T10:00:00.000Z", amount=1500000,
                   currency="NGN", plan=PLAN, customer_code="CUS_1", status="success"):
    return {
        "event": "charge.success",
        "data": {
            "id": id,
            "reference": f"ref_{id}",
            "status": status,
            "amount": amount,
            "currency": currency,
            "paid_at": paid_at,
            "customer": {"email": email, "customer_code": customer_code},
            "plan": {"plan_code": plan} if plan else {},
            "metadata": {},
        },
    }


def subscription_create(email, *, code="SUB_1", next_payment_date="2027-01-02T10:00:00.000Z",
                        customer_code="CUS_1", token="tok_1"):
    return {
        "event": "subscription.create",
        "data": {
            "subscription_code": code,
            "email_token": token,
            "status": "active",
            "next_payment_date": next_payment_date,
            "plan": {"plan_code": PLAN},
            "customer": {"email": email, "customer_code": customer_code},
        },
    }


def subscription_event(name, email, *, code="SUB_1", customer_code="CUS_1", status=None):
    return {
        "event": name,
        "data": {
            "subscription_code": code,
            "status": status or ("non-renewing" if name == "subscription.not_renew" else "complete"),
            "customer": {"email": email, "customer_code": customer_code},
        },
    }


def payment_failed(email, *, code="SUB_1", customer_code="CUS_1", invoice_code="INV_1"):
    return {
        "event": "invoice.payment_failed",
        "data": {
            "invoice_code": invoice_code,
            "subscription": {"subscription_code": code, "status": "attention",
                             "next_payment_date": "2027-01-02T10:00:00.000Z"},
            "customer": {"email": email, "customer_code": customer_code},
        },
    }


# --- signature ---------------------------------------------------------------

def _sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()


def test_signature_valid():
    body = b'{"event":"charge.success","data":{}}'
    assert verify_signature(body, _sign(body, "sk_test_abc"), "sk_test_abc") is True


def test_signature_tampered_body():
    body = b'{"event":"charge.success","data":{}}'
    assert verify_signature(body + b" ", _sign(body, "sk_test_abc"), "sk_test_abc") is False


def test_signature_wrong_secret():
    body = b'{"event":"charge.success","data":{}}'
    assert verify_signature(body, _sign(body, "sk_test_other"), "sk_test_abc") is False


def test_signature_missing_header():
    assert verify_signature(b"{}", None, "sk_test_abc") is False
    assert verify_signature(b"{}", "", "sk_test_abc") is False


def test_signature_missing_secret():
    body = b"{}"
    assert verify_signature(body, _sign(body, "x"), None) is False
    assert verify_signature(body, _sign(body, ""), "") is False


# --- helpers -----------------------------------------------------------------

def test_add_one_month_clamps_day():
    assert add_one_month(datetime(2026, 1, 31, 9)) == datetime(2026, 2, 28, 9)
    assert add_one_month(datetime(2028, 1, 31)) == datetime(2028, 2, 29)
    assert add_one_month(datetime(2026, 12, 15)) == datetime(2027, 1, 15)


def test_parse_paystack_datetime_to_naive_utc():
    assert parse_paystack_datetime("2026-12-02T10:00:00.000Z") == datetime(2026, 12, 2, 10)
    assert parse_paystack_datetime("2026-12-02T11:00:00+01:00") == datetime(2026, 12, 2, 10)
    assert parse_paystack_datetime(None) is None
    assert parse_paystack_datetime("not a date") is None


# --- events ------------------------------------------------------------------

async def test_charge_success_grants_pro(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    u = await reload(db, user)
    assert u.is_pro is True
    assert u.subscription_status == "active"
    assert u.subscription_provider == "paystack"
    assert u.paystack_customer_code == "CUS_1"
    assert u.subscription_end_date == datetime(2027, 1, 2, 10)
    assert is_pro_active(u, NOW)


async def test_apply_verified_charge_grants_pro(db, make_user, service):
    user = await make_user()
    data = charge_success(user.email)["data"]
    data["plan"] = PLAN  # the verify endpoint returns the plan code as a string
    assert await service.apply_verified_charge(user, data) is True
    u = await reload(db, user)
    assert u.is_pro and u.subscription_end_date == datetime(2027, 1, 2, 10)


async def test_charge_for_other_plan_or_currency_is_ignored(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email, id=1, amount=1000000))
    await service.apply_event(charge_success(user.email, id=2, currency="USD"))
    await service.apply_event(charge_success(user.email, id=3, plan="PLN_other"))
    await service.apply_event(charge_success(user.email, id=4, plan=None))
    await service.apply_event(charge_success(user.email, id=5, status="failed"))
    data = charge_success(user.email, id=6, currency="USD")["data"]
    assert await service.apply_verified_charge(user, data) is False
    u = await reload(db, user)
    assert u.is_pro is False
    assert u.subscription_end_date is None
    assert limits_for(u, NOW) == {"invoices": 100, "extractions": 10}


async def test_subscription_create_stores_codes_and_end_date(db, make_user, service):
    user = await make_user()
    await service.apply_event(subscription_create(user.email, next_payment_date="2027-01-05T08:00:00Z"))
    u = await reload(db, user)
    assert u.paystack_subscription_code == "SUB_1"
    assert u.paystack_email_token == "tok_1"
    assert u.paystack_customer_code == "CUS_1"
    assert u.subscription_end_date == datetime(2027, 1, 5, 8)


async def test_not_renew_sets_non_renewing_and_keeps_end_date(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(subscription_event("subscription.not_renew", user.email))
    u = await reload(db, user)
    assert u.subscription_status == "non-renewing"
    assert u.subscription_end_date == datetime(2027, 1, 2, 10)
    assert is_pro_active(u, NOW)


async def test_disable_sets_cancelled_and_keeps_end_date(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(subscription_event("subscription.disable", user.email))
    u = await reload(db, user)
    assert u.subscription_status == "cancelled"
    assert u.subscription_end_date == datetime(2027, 1, 2, 10)
    assert is_pro_active(u, NOW)


async def test_payment_failed_sets_attention(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(payment_failed(user.email))
    u = await reload(db, user)
    assert u.subscription_status == "attention"
    assert u.subscription_end_date == datetime(2027, 1, 2, 10)


async def test_events_out_of_order_and_replayed(db, make_user, service):
    user = await make_user()
    charge = charge_success(user.email)
    create = subscription_create(user.email)
    # subscription.create before charge.success, then both replayed
    await service.apply_event(create)
    await service.apply_event(charge)
    await service.apply_event(charge)
    await service.apply_event(create)
    u = await reload(db, user)
    assert u.is_pro is True
    assert u.subscription_status == "active"
    assert u.subscription_end_date == datetime(2027, 1, 2, 10)  # not extended twice

    # Even if the dedupe record were gone, a replay cannot extend: the max rule holds.
    await db.paystack_events.delete_many({})
    await service.apply_event(charge)
    u = await reload(db, user)
    assert u.subscription_end_date == datetime(2027, 1, 2, 10)

    # An older charge arriving late does not shorten the period.
    await service.apply_event(charge_success(user.email, id=999, paid_at="2026-11-20T10:00:00Z"))
    u = await reload(db, user)
    assert u.subscription_end_date == datetime(2027, 1, 2, 10)
    assert await db.paystack_events.count_documents({"key": "charge.success:1001"}) == 1


async def test_late_disable_for_old_subscription_is_ignored(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email, id=1))
    await service.apply_event(subscription_create(user.email, code="SUB_old", token="tok_old"))
    await service.apply_event(subscription_event("subscription.not_renew", user.email, code="SUB_old"))
    # Re-subscribes before the period ends.
    await service.apply_event(charge_success(user.email, id=2, paid_at="2026-12-20T10:00:00Z"))
    await service.apply_event(subscription_create(user.email, code="SUB_new", token="tok_new",
                                                  next_payment_date="2027-01-20T10:00:00Z"))
    # The old subscription's disable arrives late.
    await service.apply_event(subscription_event("subscription.disable", user.email, code="SUB_old"))
    u = await reload(db, user)
    assert u.paystack_subscription_code == "SUB_new"
    assert u.paystack_email_token == "tok_new"
    assert u.subscription_status == "active"
    assert u.subscription_end_date == datetime(2027, 1, 20, 10)
    assert is_pro_active(u, NOW)


async def test_grace_keeps_pro_until_end_then_free(db, make_user, service):
    user = await make_user()
    await db.invoices.insert_one({"user_id": user.id, "number": "INV-1", "created_at": NOW})
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(subscription_event("subscription.disable", user.email))
    u = await reload(db, user)
    assert u.subscription_status == "cancelled"
    assert is_pro_active(u, NOW)
    assert limits_for(u, NOW)["invoices"] is None

    later = u.subscription_end_date + timedelta(seconds=1)
    assert not is_pro_active(u, later)
    assert limits_for(u, later) == {"invoices": 100, "extractions": 10}
    assert await db.invoices.count_documents({"user_id": user.id}) == 1


async def test_user_found_by_customer_code_then_email(db, make_user, service):
    user = await make_user(email="Ada@Example.com")
    # email lookup (case-insensitive)
    await service.apply_event(charge_success("ADA@example.com", customer_code="CUS_ada"))
    u = await reload(db, user)
    assert u.paystack_customer_code == "CUS_ada"
    # later events found by customer code even with a different email
    await service.apply_event(subscription_create("changed@example.com", customer_code="CUS_ada", code="SUB_ada"))
    u = await reload(db, user)
    assert u.paystack_subscription_code == "SUB_ada"


async def test_unknown_user_is_ignored(db, make_user, service, caplog):
    await service.apply_event(charge_success("nobody@example.com", customer_code="CUS_x"))
    assert await db.users.count_documents({"is_pro": True}) == 0
    assert "nobody@example.com" not in caplog.text


async def test_unknown_event_is_ignored(db, make_user, service):
    user = await make_user()
    await service.apply_event({"event": "transfer.success", "data": {"id": 5}})
    await service.apply_event({"event": "charge.success"})  # no data
    await service.apply_event({})
    u = await reload(db, user)
    assert u.is_pro is False


async def test_admin_grant_without_end_date_is_not_shortened(db, make_user, service):
    user = await make_user()
    await UserRepository(db).set_pro(user.id, True)  # no end date
    await service.apply_event(charge_success(user.email))
    u = await reload(db, user)
    assert u.is_pro is True
    assert u.subscription_end_date is None
