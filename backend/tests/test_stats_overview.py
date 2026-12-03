"""GET /v1/stats/overview: growth-message counts (counts only, sent rows only, inside the range)."""

from datetime import datetime, timedelta

import pytest

from app.core.config import settings

TOKEN = "test-stats-token"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
FORBIDDEN_KEYS = {"email", "emails", "name", "names", "full_name", "referral_source_other", "user_id", "user_ids", "id"}


@pytest.fixture(autouse=True)
def stats_token(monkeypatch):
    monkeypatch.setattr(settings, "STATS_API_TOKEN", TOKEN)


def _walk_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _walk_keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_keys(item)


async def _log(db, user_id, message, status, created_at):
    await db.message_log.insert_one(
        {"user_id": user_id, "message": message, "channels": ["email"], "status": status, "created_at": created_at}
    )


async def test_growth_counts_only_sent_rows_in_window(app_client, db):
    now = datetime.utcnow()
    inside = now - timedelta(days=1)
    outside = now - timedelta(days=40)

    # one row of every status for each message, all inside the window: only "sent" counts
    for message in ("welcome", "nudge1", "nudge2", "nudge2_backfill"):
        for i, status in enumerate(("sent", "skipped", "failed", "sending")):
            await _log(db, f"{message}-{status}-{i}", message, status, inside)
    # extra sent rows for welcome and nudge1, to tell the counts apart
    await _log(db, "w-extra-1", "welcome", "sent", inside)
    await _log(db, "w-extra-2", "welcome", "sent", inside)
    await _log(db, "n1-extra", "nudge1", "sent", inside)
    # sent rows outside the window are excluded
    await _log(db, "w-old", "welcome", "sent", outside)
    await _log(db, "n2-old", "nudge2", "sent", outside)
    await _log(db, "n2b-old", "nudge2_backfill", "sent", outside)

    resp = await app_client.get("/v1/stats/overview", headers=HEADERS)

    assert resp.status_code == 200
    growth = resp.json()["growth"]
    assert growth == {
        "welcomes_sent": 3,
        "nudge1_sent": 2,
        "nudge2_sent": 1,
        "nudge2_backfill_sent": 1,
        "first_invoice_within_7d": 0,
    }


async def test_growth_respects_from_and_to(app_client, db):
    now = datetime.utcnow()
    await _log(db, "a", "welcome", "sent", now - timedelta(days=10))
    await _log(db, "b", "welcome", "sent", now - timedelta(days=2))

    day = lambda d: (now - timedelta(days=d)).date().isoformat()
    resp = await app_client.get(
        "/v1/stats/overview", params={"from": day(12), "to": day(8)}, headers=HEADERS
    )

    assert resp.status_code == 200
    assert resp.json()["growth"]["welcomes_sent"] == 1


async def test_first_invoice_within_7d_and_counts_only_payload(app_client, db, make_user):
    now = datetime.utcnow()
    signup = now - timedelta(days=20)

    fast = await make_user(created_at=signup, referral_source="other", referral_source_other="my secret friend")
    slow = await make_user(created_at=signup)
    none = await make_user(created_at=signup)
    old = await make_user(created_at=now - timedelta(days=100))  # signed up before the window

    await db.invoices.insert_one({"user_id": fast.id, "created_at": signup + timedelta(days=3)})
    await db.invoices.insert_one({"user_id": slow.id, "created_at": signup + timedelta(days=9)})
    await db.invoices.insert_one({"user_id": old.id, "created_at": now - timedelta(days=99)})
    await _log(db, fast.id, "welcome", "sent", now - timedelta(days=1))

    resp = await app_client.get("/v1/stats/overview", headers=HEADERS)

    assert resp.status_code == 200
    body = resp.json()
    assert body["growth"]["first_invoice_within_7d"] == 1
    assert body["growth"]["first_invoice_within_7d"] == body["activation"]["activated"]
    assert body["growth"]["welcomes_sent"] == 1

    keys = set(_walk_keys(body))
    assert not keys & FORBIDDEN_KEYS
    text = resp.text
    for secret in (fast.email, slow.email, none.email, "my secret friend", "Test User", fast.id):
        assert secret not in text


async def test_paystack_charge_counts_in_pro_new_in_range(app_client, db, make_user, monkeypatch):
    from app.services.subscriptions import SubscriptionService

    monkeypatch.setattr(settings, "PAYSTACK_PLAN_CODE_NGN", "PLN_stats")
    monkeypatch.setattr(settings, "PRO_PRICE_NGN_KOBO", 1500000)
    user = await make_user()
    paid_at = (datetime.utcnow() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    await SubscriptionService(db).apply_event({
        "event": "charge.success",
        "data": {
            "id": 777, "reference": "ref_777", "status": "success", "amount": 1500000, "currency": "NGN",
            "paid_at": paid_at, "customer": {"email": user.email, "customer_code": "CUS_s"},
            "plan": {"plan_code": "PLN_stats"}, "metadata": {},
        },
    })

    resp = await app_client.get("/v1/stats/overview", headers=HEADERS)

    assert resp.status_code == 200
    pro = resp.json()["pro"]
    assert pro["new_in_range"] == 1
    assert pro["active"] == 1
