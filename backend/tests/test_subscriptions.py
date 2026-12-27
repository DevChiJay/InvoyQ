"""Paystack subscription state: webhook signature, event handling and Pro grace."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta

import pytest
from bson import ObjectId

from app.core.config import settings
from app.db.indexes import create_all_indexes
from app.repositories.user_repository import UserRepository
from app.services.paystack import verify_signature
from app.services.plans import is_pro_active, limits_for
from app.services.subscriptions import SubscriptionService, add_one_month, parse_paystack_datetime

PLAN = "PLN_test_pro_ngn"
NOW = datetime(2026, 12, 2, 12, 0, 0)
END = datetime(2027, 1, 3, 10)  # paid 2026-12-02 10:00 UTC + 1 month + 1 day buffer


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
                        customer_code="CUS_1", token="tok_1", plan=PLAN):
    return {
        "event": "subscription.create",
        "data": {
            "subscription_code": code,
            "email_token": token,
            "status": "active",
            "next_payment_date": next_payment_date,
            "plan": {"plan_code": plan} if plan else {},
            "customer": {"email": email, "customer_code": customer_code},
        },
    }


def subscription_event(name, email, *, code="SUB_1", customer_code="CUS_1", status=None,
                       plan=None, next_payment_date=None):
    data = {
        "subscription_code": code,
        "status": status or ("non-renewing" if name == "subscription.not_renew" else "complete"),
        "customer": {"email": email, "customer_code": customer_code},
    }
    if plan:
        data["plan"] = {"plan_code": plan}
    if next_payment_date:
        data["next_payment_date"] = next_payment_date
    return {"event": name, "data": data}


def payment_failed(email, *, code="SUB_1", customer_code="CUS_1", invoice_code="INV_1",
                   next_payment_date="2027-01-02T10:00:00.000Z"):
    return {
        "event": "invoice.payment_failed",
        "data": {
            "invoice_code": invoice_code,
            "subscription": {"subscription_code": code, "status": "attention",
                             "next_payment_date": next_payment_date},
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
    assert u.subscription_end_date == END
    assert is_pro_active(u, NOW)


async def test_new_period_charge_sets_start_date_but_renewal_does_not(db, make_user, service):
    user = await make_user()
    assert user.subscription_start_date is None
    await service.apply_event(charge_success(user.email, id=1, paid_at="2026-12-02T10:00:00.000Z"))
    assert (await reload(db, user)).subscription_start_date == datetime(2026, 12, 2, 10)

    # renewal one month later while still Pro: start date is kept
    later = SubscriptionService(db, now=lambda: datetime(2027, 1, 2, 12))
    await later.apply_event(charge_success(user.email, id=2, paid_at="2027-01-02T10:00:00.000Z"))
    u = await reload(db, user)
    assert u.subscription_start_date == datetime(2026, 12, 2, 10)
    assert u.subscription_end_date == datetime(2027, 2, 3, 10)

    # replay of the first charge cannot pull it back or change it
    await later.apply_event(charge_success(user.email, id=1, paid_at="2026-12-02T10:00:00.000Z"))
    assert (await reload(db, user)).subscription_start_date == datetime(2026, 12, 2, 10)


async def test_charge_after_lapse_starts_a_new_period(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email, id=1, paid_at="2026-12-02T10:00:00.000Z"))
    back = SubscriptionService(db, now=lambda: datetime(2027, 3, 10, 12))  # well past END
    await back.apply_event(charge_success(user.email, id=3, paid_at="2027-03-10T10:00:00.000Z"))
    u = await reload(db, user)
    assert u.subscription_start_date == datetime(2027, 3, 10, 10)
    assert is_pro_active(u, datetime(2027, 3, 10, 12))


async def test_verified_charge_sets_start_date(db, make_user, service):
    user = await make_user()
    data = charge_success(user.email)["data"]
    data["plan"] = PLAN
    await service.apply_verified_charge(user, data)
    assert (await reload(db, user)).subscription_start_date == datetime(2026, 12, 2, 10)


async def test_apply_verified_charge_grants_pro(db, make_user, service):
    user = await make_user()
    data = charge_success(user.email)["data"]
    data["plan"] = PLAN  # the verify endpoint returns the plan code as a string
    assert await service.apply_verified_charge(user, data) is True
    u = await reload(db, user)
    assert u.is_pro and u.subscription_end_date == END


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
    assert u.subscription_end_date == END
    assert is_pro_active(u, NOW)


async def test_disable_sets_cancelled_and_keeps_end_date(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(subscription_event("subscription.disable", user.email))
    u = await reload(db, user)
    assert u.subscription_status == "cancelled"
    assert u.subscription_end_date == END
    assert is_pro_active(u, NOW)


async def test_payment_failed_sets_attention(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(payment_failed(user.email))
    u = await reload(db, user)
    assert u.subscription_status == "attention"
    assert u.subscription_end_date == END


async def test_payment_failed_never_extends_end_date(db, make_user, service):
    """A failed renewal never extends Pro: grace is the paid period only."""
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(payment_failed(user.email, next_payment_date="2027-02-05T10:00:00.000Z"))
    u = await reload(db, user)
    assert u.subscription_status == "attention"
    assert u.subscription_end_date == END
    assert not is_pro_active(u, END + timedelta(seconds=1))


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
    assert u.subscription_end_date == END  # not extended twice

    # Even if the dedupe record were gone, a replay cannot extend: the max rule holds.
    await db.paystack_events.delete_many({})
    await service.apply_event(charge)
    u = await reload(db, user)
    assert u.subscription_end_date == END

    # An older charge arriving late does not shorten the period.
    await service.apply_event(charge_success(user.email, id=999, paid_at="2026-11-20T10:00:00Z"))
    u = await reload(db, user)
    assert u.subscription_end_date == END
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
    assert u.subscription_end_date == datetime(2027, 1, 21, 10)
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


# --- review follow-ups -------------------------------------------------------

async def test_late_disable_before_new_create_ends_active(db, make_user, service):
    """Old subscription's disable arrives before the new subscription.create."""
    user = await make_user()
    await service.apply_event(charge_success(user.email, id=1))
    await service.apply_event(subscription_create(user.email, code="SUB_old", token="tok_old"))
    await service.apply_event(subscription_event("subscription.not_renew", user.email, code="SUB_old"))
    await service.apply_event(charge_success(user.email, id=2, paid_at="2026-12-20T10:00:00Z"))
    await service.apply_event(subscription_event("subscription.disable", user.email, code="SUB_old"))
    u = await reload(db, user)
    assert u.subscription_status == "cancelled"  # still the stored subscription at this point
    await service.apply_event(subscription_create(user.email, code="SUB_new", token="tok_new",
                                                  next_payment_date="2027-01-20T10:00:00Z"))
    u = await reload(db, user)
    assert u.subscription_status == "active"
    assert u.paystack_subscription_code == "SUB_new"
    assert is_pro_active(u, NOW)


@pytest.mark.parametrize("name,expected", [("subscription.disable", "cancelled"),
                                           ("subscription.not_renew", "non-renewing")])
async def test_retried_charge_after_cancel_keeps_status(db, make_user, service, name, expected):
    user = await make_user()
    charge = charge_success(user.email)
    await service.apply_event(charge)
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(subscription_event(name, user.email))
    # Same-period charge delivered again: via verify, and as a webhook with the dedupe record gone.
    assert await service.apply_verified_charge(user, charge["data"]) is True
    await db.paystack_events.delete_many({})
    await service.apply_event(charge)
    u = await reload(db, user)
    assert u.subscription_status == expected
    assert u.subscription_end_date == END


async def test_charge_end_date_has_one_day_buffer(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email, paid_at="2026-01-31T23:00:00Z"))
    u = await reload(db, user)
    assert u.subscription_end_date == datetime(2026, 3, 1, 23)  # Feb 28 + 1 day


async def test_status_event_next_payment_date_raises_end_for_current_subscription(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(payment_failed(user.email))  # next_payment_date before END: no change
    assert (await reload(db, user)).subscription_end_date == END
    await service.apply_event(subscription_event("subscription.not_renew", user.email,
                                                 next_payment_date="2027-01-10T10:00:00Z"))
    u = await reload(db, user)
    assert u.subscription_status == "non-renewing"
    assert u.subscription_end_date == datetime(2027, 1, 10, 10)
    # Not for an old subscription.
    await service.apply_event(subscription_event("subscription.disable", user.email, code="SUB_other",
                                                 next_payment_date="2027-03-01T10:00:00Z"))
    assert (await reload(db, user)).subscription_end_date == datetime(2027, 1, 10, 10)


async def test_subscription_create_does_not_revive_lapsed_user(db, make_user, service):
    lapsed_end = datetime(2026, 11, 1)
    user = await make_user(is_pro=True, subscription_end_date=lapsed_end)
    await service.apply_event(subscription_create(user.email, plan=None))
    u = await reload(db, user)
    assert u.paystack_subscription_code is None  # no plan code: it could be another service's subscription
    assert u.subscription_end_date == lapsed_end
    assert not is_pro_active(u, NOW)

    free = await make_user()
    await service.apply_event(subscription_create(free.email, code="SUB_2", customer_code="CUS_2"))
    u = await reload(db, free)
    assert u.is_pro is False and not is_pro_active(u, NOW)


async def test_charge_found_by_metadata_user_id_first(db, make_user, service):
    owner = await make_user()
    other = await make_user()
    event = charge_success(other.email, customer_code="CUS_owner")
    event["data"]["metadata"] = json.dumps({"user_id": owner.id})  # Paystack may send a JSON string
    await service.apply_event(event)
    assert (await reload(db, owner)).is_pro is True
    assert (await reload(db, other)).is_pro is False

    # Invalid or unknown metadata ids fall back to the usual lookup.
    event = charge_success(other.email, id=2, customer_code="CUS_other")
    event["data"]["metadata"] = {"user_id": "not-an-id"}
    await service.apply_event(event)
    assert (await reload(db, other)).is_pro is True


async def test_email_match_replacing_customer_code_is_logged(db, make_user, service, caplog):
    user = await make_user(paystack_customer_code="CUS_old")
    caplog.set_level("INFO", logger="app.services.subscriptions")
    await service.apply_event(charge_success(user.email, customer_code="CUS_new"))
    u = await reload(db, user)
    assert u.paystack_customer_code == "CUS_new"
    assert "replaces stored customer CUS_old" in caplog.text and user.id in caplog.text
    assert user.email not in caplog.text


async def test_status_event_without_stored_subscription_needs_our_plan(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))  # no subscription.create yet
    await service.apply_event(subscription_event("subscription.not_renew", user.email))
    assert (await reload(db, user)).subscription_status == "active"
    await service.apply_event(subscription_event("subscription.disable", user.email, plan="PLN_other"))
    assert (await reload(db, user)).subscription_status == "active"
    await service.apply_event(subscription_event("subscription.disable", user.email, code="SUB_2", plan=PLAN))
    assert (await reload(db, user)).subscription_status == "cancelled"


# --- Paystack's next_payment_date (shown as the next charge date) ------------------

async def test_subscription_create_stores_next_payment_date(db, make_user, service):
    user = await make_user()
    await service.apply_event(subscription_create(user.email, next_payment_date="2027-01-02T10:00:00.000Z"))
    assert (await reload(db, user)).subscription_next_payment_date == datetime(2027, 1, 2, 10)


async def test_charge_success_with_next_payment_date_stores_it(db, make_user, service):
    user = await make_user()
    event = charge_success(user.email)
    event["data"]["subscription"] = {"next_payment_date": "2027-01-02T10:00:00.000Z"}
    await service.apply_event(event)
    assert (await reload(db, user)).subscription_next_payment_date == datetime(2027, 1, 2, 10)


async def test_charge_success_without_next_payment_date_leaves_it(db, make_user, service):
    user = await make_user()
    await service.apply_event(subscription_create(user.email))
    await service.apply_event(charge_success(user.email))
    assert (await reload(db, user)).subscription_next_payment_date == datetime(2027, 1, 2, 10)


async def test_older_next_payment_date_does_not_move_it_back(db, make_user, service):
    user = await make_user()
    await service.apply_event(subscription_create(user.email, next_payment_date="2027-02-02T10:00:00Z"))
    await service.apply_event(subscription_create(user.email, next_payment_date="2027-01-02T10:00:00Z"))
    assert (await reload(db, user)).subscription_next_payment_date == datetime(2027, 2, 2, 10)


async def test_payment_failed_does_not_store_next_payment_date(db, make_user, service):
    user = await make_user()
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email, next_payment_date=None))
    await service.apply_event(payment_failed(user.email, next_payment_date="2027-03-01T10:00:00Z"))
    assert (await reload(db, user)).subscription_next_payment_date is None


@pytest.mark.parametrize("plan", ["PLN_other_service", None])
async def test_another_services_subscription_never_touches_our_user(db, make_user, service, plan):
    """Another service shares the Paystack account, and a customer can use both."""
    user = await make_user(email="both@example.com")
    await service.apply_event(charge_success(user.email))
    await service.apply_event(subscription_create(user.email))
    before = await db.users.find_one({"_id": ObjectId(user.id)})
    for name in ("subscription.create", "subscription.disable", "subscription.not_renew", "invoice.payment_failed"):
        for code in ("SUB_theirs", None):
            await service.apply_event({"event": name, "data": {
                "id": 9, "subscription_code": code, "plan": {"plan_code": plan} if plan else None, "status": "active",
                "customer": {"email": user.email, "customer_code": "CUS_1"},
            }})
    assert await db.users.find_one({"_id": ObjectId(user.id)}) == before
