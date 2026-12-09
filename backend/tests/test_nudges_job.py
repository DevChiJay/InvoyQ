"""The growth message job: real Mongo, fake email + push senders injected."""

import asyncio
import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from bson import ObjectId

from app.core.config import settings
from app.db.indexes import create_all_indexes
from app.jobs import nudges
from app.jobs.nudges import run_backfill, run_once, send_welcome_now
from app.repositories.message_log_repository import MessageLogRepository
from app.repositories.push_token_repository import PushTokenRepository
from app.services.push import PushResult, PushService

SHIP = date(2026, 12, 1)
# 09:00 UTC == 10:00 Lagos, inside the 09-19 send window
VERIFIED = datetime(2026, 12, 2, 9, 0)


class FakeEmail:
    def __init__(self, fail: bool = False):
        self.sent: list[tuple[str, str]] = []  # (to_email, subject)
        self.fail = fail

    async def __call__(self, to_email, content, unsubscribe_url):
        await asyncio.sleep(0)  # let concurrent runs interleave
        if self.fail:
            raise OSError("smtp down")
        assert "/v1/growth/unsubscribe?token=" in unsubscribe_url
        self.sent.append((to_email, content.subject))


class FakePush:
    def __init__(self, dead: list[str] | None = None):
        self.sent: list[tuple[list[str], str]] = []  # (tokens, title)
        self.dead = dead or []

    async def __call__(self, tokens, title, body, data):
        await asyncio.sleep(0)
        self.sent.append((list(tokens), title))
        return PushResult(
            delivered=len([t for t in tokens if t not in self.dead]),
            dead_tokens=[t for t in tokens if t in self.dead],
        )


@pytest.fixture(autouse=True)
async def growth_on(monkeypatch, db):
    monkeypatch.setattr(settings, "GROWTH_EMAILS_ENABLED", True)
    monkeypatch.setattr(settings, "PUSH_ENABLED", True)
    monkeypatch.setattr(settings, "GROWTH_SHIP_DATE", SHIP)
    monkeypatch.setattr(settings, "GROWTH_SEND_WINDOW", "09-19")
    await create_all_indexes(db)


async def add_invoice(db, user_id, **fields):
    await db.invoices.insert_one({"user_id": user_id, "number": f"INV-{ObjectId()}", **fields})


async def log_rows(db, user_id):
    return {r["message"]: r async for r in db.message_log.find({"user_id": user_id})}


# ---------- welcome on verify ----------

async def test_welcome_sent_on_verify_once(db, app_client, make_user, smtp_outbox):
    user = await make_user(
        is_verified=False,
        verified_at=None,
        verification_token="tok-1",
        verification_token_expires=datetime.utcnow() + timedelta(hours=1),
    )

    r1 = await app_client.get("/v1/auth/verify-email", params={"token": "tok-1"})
    r2 = await app_client.get("/v1/auth/verify-email", params={"token": "tok-1"})
    assert r1.status_code == 200
    assert r2.status_code == 400
    # A second attempt through the same path (e.g. the job racing the request) sends nothing
    assert await send_welcome_now(db, user.id) is False

    assert [m["Subject"] for m in smtp_outbox] == ["Your InvoyQ account is ready"]
    stored = await db.users.find_one({"_id": ObjectId(user.id)})
    assert stored["is_verified"] is True and stored["verified_at"] is not None
    rows = await log_rows(db, user.id)
    assert rows["welcome"]["status"] == "sent" and rows["welcome"]["channels"] == ["email"]


async def test_welcome_sent_on_first_google_sign_in(db, smtp_outbox):
    from app.api.v1.auth import _find_or_create_google_user
    from app.repositories.user_repository import UserRepository

    id_info = {"sub": "g-1", "email": "g@example.com", "email_verified": True, "name": "Gee Test"}
    user = await _find_or_create_google_user(UserRepository(db), id_info)
    await _find_or_create_google_user(UserRepository(db), id_info)  # second sign-in

    assert user.verified_at is not None
    assert [(m["To"], m["Subject"]) for m in smtp_outbox] == [("g@example.com", "Your InvoyQ account is ready")]
    assert "Hi Gee," in smtp_outbox[0].get_payload()[0].get_payload()


async def test_welcome_on_verify_respects_the_master_switch(db, app_client, make_user, smtp_outbox, monkeypatch):
    monkeypatch.setattr(settings, "GROWTH_EMAILS_ENABLED", False)
    user = await make_user(
        is_verified=False,
        verification_token="tok-2",
        verification_token_expires=datetime.utcnow() + timedelta(hours=1),
    )
    r = await app_client.get("/v1/auth/verify-email", params={"token": "tok-2"})
    assert r.status_code == 200
    assert smtp_outbox == []
    assert await log_rows(db, user.id) == {}


# ---------- the schedule ----------

async def test_job_sends_nudge1_then_nudge2_and_stops_on_first_invoice(db, make_user):
    keeps_going = await make_user(verified_at=VERIFIED)
    buys_in = await make_user(verified_at=VERIFIED)
    email, push = FakeEmail(), FakePush()

    async def run(at):
        return await run_once(db, at, email_sender=email, push_sender=push)

    assert await run(VERIFIED + timedelta(minutes=30)) == {"welcome": {"sent": 2}}
    assert await run(VERIFIED + timedelta(hours=2)) == {}  # nothing else the same day
    assert await run(VERIFIED + timedelta(hours=24, minutes=5)) == {"nudge1": {"sent": 2}}
    assert await run(VERIFIED + timedelta(hours=27)) == {}  # one per Lagos day

    await add_invoice(db, buys_in.id, is_deleted=True)  # a soft-deleted invoice still counts
    assert await run(VERIFIED + timedelta(hours=72, minutes=5)) == {"nudge2": {"sent": 1}}
    assert await run(VERIFIED + timedelta(days=4, minutes=5)) == {}
    assert await run(VERIFIED + timedelta(days=6, minutes=5)) == {}

    subjects_for = lambda u: [s for to, s in email.sent if to == u.email]  # noqa: E731
    assert subjects_for(keeps_going) == [
        "Your InvoyQ account is ready",
        "Your first invoice takes about a minute",
        "Prefer to type it in yourself?",
    ]
    assert subjects_for(buys_in) == [
        "Your InvoyQ account is ready",
        "Your first invoice takes about a minute",
    ]
    assert push.sent == []  # nobody registered a device


async def test_job_waits_for_the_send_window(db, make_user):
    # Verified 23:50 Lagos (22:50 UTC): the welcome waits for 09:00 Lagos next morning
    user = await make_user(verified_at=datetime(2026, 12, 2, 22, 50))
    email = FakeEmail()
    assert await run_once(db, datetime(2026, 12, 2, 23, 0), email_sender=email, push_sender=FakePush()) == {}
    assert await run_once(db, datetime(2026, 12, 3, 8, 0), email_sender=email, push_sender=FakePush()) == {"welcome": {"sent": 1}}
    assert email.sent == [(user.email, "Your InvoyQ account is ready")]


async def test_concurrent_runs_send_once(db, make_user):
    user = await make_user(verified_at=VERIFIED)
    email = FakeEmail()
    at = VERIFIED + timedelta(minutes=30)

    await asyncio.gather(
        run_once(db, at, email_sender=email, push_sender=FakePush()),
        run_once(db, at, email_sender=email, push_sender=FakePush()),
    )

    assert email.sent == [(user.email, "Your InvoyQ account is ready")]
    assert await db.message_log.count_documents({"user_id": user.id}) == 1


async def test_invoice_created_mid_run_blocks_send(db, make_user, monkeypatch):
    user = await make_user(verified_at=VERIFIED)
    real_facts = nudges._user_facts

    async def facts_then_invoice(db_, user_doc, now):
        facts = await real_facts(db_, user_doc, now)
        await add_invoice(db, user.id)  # the user creates an invoice after the job looked
        return facts

    monkeypatch.setattr(nudges, "_user_facts", facts_then_invoice)
    email = FakeEmail()
    assert await run_once(db, VERIFIED + timedelta(minutes=30), email_sender=email, push_sender=FakePush()) == {}
    assert email.sent == []
    assert await log_rows(db, user.id) == {}


async def test_opted_out_user_gets_no_email_but_gets_push_if_allowed(db, make_user):
    user = await make_user(verified_at=VERIFIED, growth_email_opt_out=True)
    await PushTokenRepository(db).upsert(user.id, "ExponentPushToken[a]", "ios")
    email, push = FakeEmail(), FakePush()

    assert await run_once(db, VERIFIED + timedelta(minutes=30), email_sender=email, push_sender=push) == {
        "welcome": {"skipped": 1}
    }
    await run_once(db, VERIFIED + timedelta(hours=24, minutes=5), email_sender=email, push_sender=push)

    assert email.sent == []
    assert push.sent == [(["ExponentPushToken[a]"], "Got a WhatsApp order?")]
    rows = await log_rows(db, user.id)
    assert rows["welcome"]["status"] == "skipped"  # welcome is email-only
    assert rows["nudge1"]["status"] == "sent" and rows["nudge1"]["channels"] == ["push"]


async def test_push_opt_out_and_no_token_means_no_push(db, make_user):
    opted_out = await make_user(verified_at=VERIFIED, push_opt_out=True)
    await PushTokenRepository(db).upsert(opted_out.id, "ExponentPushToken[b]", "android")
    no_token = await make_user(verified_at=VERIFIED)
    email, push = FakeEmail(), FakePush()

    await run_once(db, VERIFIED + timedelta(minutes=30), email_sender=email, push_sender=push)
    await run_once(db, VERIFIED + timedelta(hours=24, minutes=5), email_sender=email, push_sender=push)

    assert push.sent == []
    assert sorted(to for to, s in email.sent if s.startswith("Your first invoice")) == sorted(
        [opted_out.email, no_token.email]
    )
    assert (await log_rows(db, opted_out.id))["nudge1"]["channels"] == ["email"]


async def test_push_is_off_without_its_switch(db, make_user, monkeypatch):
    monkeypatch.setattr(settings, "PUSH_ENABLED", False)
    user = await make_user(verified_at=VERIFIED, growth_email_opt_out=True)
    await PushTokenRepository(db).upsert(user.id, "ExponentPushToken[c]", "ios")
    push = FakePush()
    await run_once(db, VERIFIED + timedelta(hours=24, minutes=5), email_sender=FakeEmail(), push_sender=push)
    assert push.sent == []
    assert (await log_rows(db, user.id))["welcome"]["status"] == "skipped"


async def test_smtp_failure_is_marked_failed_and_not_retried(db, make_user):
    user = await make_user(verified_at=VERIFIED)
    summary = await run_once(
        db, VERIFIED + timedelta(minutes=30), email_sender=FakeEmail(fail=True), push_sender=FakePush()
    )
    assert summary == {"welcome": {"failed": 1}}
    assert (await log_rows(db, user.id))["welcome"]["status"] == "failed"

    email = FakeEmail()
    await run_once(db, VERIFIED + timedelta(minutes=45), email_sender=email, push_sender=FakePush())
    assert email.sent == []


async def test_unverified_user_gets_nothing(db, make_user):
    user = await make_user(is_verified=False)
    email, push = FakeEmail(), FakePush()
    await PushTokenRepository(db).upsert(user.id, "ExponentPushToken[d]", "ios")
    for hours in (0.5, 24.1, 72.1):
        await run_once(db, user.created_at + timedelta(hours=hours), email_sender=email, push_sender=push)
    assert email.sent == [] and push.sent == []
    assert await log_rows(db, user.id) == {}


async def test_switch_off_or_dry_run_sends_and_claims_nothing(db, make_user, monkeypatch):
    user = await make_user(verified_at=VERIFIED)
    email = FakeEmail()
    at = VERIFIED + timedelta(minutes=30)

    assert await run_once(db, at, email_sender=email, push_sender=FakePush(), dry_run=True) == {"welcome": {"due": 1}}
    monkeypatch.setattr(settings, "GROWTH_EMAILS_ENABLED", False)
    assert await run_once(db, at, email_sender=email, push_sender=FakePush()) == {}

    assert email.sent == []
    assert await log_rows(db, user.id) == {}


# ---------- push token cleanup ----------

async def test_device_not_registered_removes_token(db, make_user):
    user = await make_user(verified_at=VERIFIED, growth_email_opt_out=True)
    tokens = PushTokenRepository(db)
    await tokens.upsert(user.id, "ExponentPushToken[live]", "ios")
    await tokens.upsert(user.id, "ExponentPushToken[gone]", "android")
    requests: list[httpx.Request] = []

    def expo(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        tickets = [
            {"status": "ok", "id": "1"}
            if m["to"] == "ExponentPushToken[live]"
            else {"status": "error", "message": "gone", "details": {"error": "DeviceNotRegistered"}}
            for m in json.loads(request.content)
        ]
        return httpx.Response(200, json={"data": tickets})

    push = PushService(access_token="expo-test", transport=httpx.MockTransport(expo))
    await MessageLogRepository(db).claim(user.id, "welcome", now=VERIFIED)
    await run_once(db, VERIFIED + timedelta(hours=24, minutes=5), email_sender=FakeEmail(), push_sender=push.send)

    assert len(requests) == 1
    assert str(requests[0].url) == "https://exp.host/--/api/v2/push/send"
    assert requests[0].headers["authorization"] == "Bearer expo-test"
    body = json.loads(requests[0].content)
    assert {m["title"] for m in body} == {"Got a WhatsApp order?"}
    assert body[0]["data"] == {"url": "invoyq://invoices/create"}
    assert await tokens.tokens_for_user(user.id) == ["ExponentPushToken[live]"]
    assert (await log_rows(db, user.id))["nudge1"]["channels"] == ["push"]


async def test_push_ticket_errors_are_not_delivered(db, make_user, caplog):
    user = await make_user(verified_at=VERIFIED, growth_email_opt_out=True)
    await PushTokenRepository(db).upsert(user.id, "ExponentPushToken[limited]", "ios")

    def expo(request: httpx.Request) -> httpx.Response:
        error = {"status": "error", "message": "ExponentPushToken[limited] is rate limited",
                 "details": {"error": "MessageRateExceeded"}}
        return httpx.Response(200, json={"data": [error for _ in json.loads(request.content)]})

    push = PushService(transport=httpx.MockTransport(expo))
    await MessageLogRepository(db).claim(user.id, "welcome", now=VERIFIED)
    summary = await run_once(
        db, VERIFIED + timedelta(hours=24, minutes=5), email_sender=FakeEmail(), push_sender=push.send
    )

    assert summary == {"nudge1": {"failed": 1}}
    row = (await log_rows(db, user.id))["nudge1"]
    assert row["status"] == "failed" and row["channels"] == []
    assert await PushTokenRepository(db).tokens_for_user(user.id) == ["ExponentPushToken[limited]"]
    assert "MessageRateExceeded" in caplog.text
    assert "ExponentPushToken" not in caplog.text  # tokens never logged


async def test_push_service_batches_by_100_without_auth_when_no_token():
    batches: list[httpx.Request] = []

    def expo(request: httpx.Request) -> httpx.Response:
        batches.append(request)
        n = len(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"status": "ok", "id": str(i)} for i in range(n)]})

    push = PushService(access_token=None, transport=httpx.MockTransport(expo))
    result = await push.send([f"ExponentPushToken[{i}]" for i in range(150)], "t", "b", {})
    assert result.delivered == 150 and result.dead_tokens == []
    assert [len(json.loads(r.content)) for r in batches] == [100, 50]
    assert "authorization" not in batches[0].headers


# ---------- one-off nudge 2 backfill ----------

BACKFILL_NOW = datetime(2026, 12, 1, 10, 0)  # ship day, 11:00 Lagos


async def _backfill_users(make_user, db):
    recent = await make_user(verified_at=BACKFILL_NOW - timedelta(days=3))
    old_row = await make_user()  # no verified_at: falls back to created_at
    await db.users.update_one(
        {"_id": ObjectId(old_row.id)},
        {"$set": {"created_at": BACKFILL_NOW - timedelta(days=10)}, "$unset": {"verified_at": ""}},
    )
    too_old = await make_user(verified_at=BACKFILL_NOW - timedelta(days=15))
    has_invoice = await make_user(verified_at=BACKFILL_NOW - timedelta(days=2))
    await add_invoice(db, has_invoice.id, is_deleted=True)
    opted_out = await make_user(verified_at=BACKFILL_NOW - timedelta(days=2), growth_email_opt_out=True)
    unverified = await make_user(is_verified=False)
    return recent, old_row, too_old, has_invoice, unverified, opted_out


async def test_backfill_targets_only_last_14_days_with_zero_invoices(db, make_user):
    recent, old_row, *others, opted_out = await _backfill_users(make_user, db)
    email = FakeEmail()

    # the opted-out user is backfilled too (no email, no push token here, so only skipped)
    assert await run_backfill(db, BACKFILL_NOW, email_sender=email, push_sender=FakePush()) == {
        "sent": 2,
        "skipped": 1,
    }

    assert sorted(email.sent) == sorted(
        [(recent.email, "Prefer to type it in yourself?"), (old_row.email, "Prefer to type it in yourself?")]
    )
    for other in others:
        assert await log_rows(db, other.id) == {}
    assert (await log_rows(db, opted_out.id))["nudge2_backfill"]["status"] == "skipped"


async def test_backfill_is_idempotent(db, make_user):
    await _backfill_users(make_user, db)
    email = FakeEmail()
    await run_backfill(db, BACKFILL_NOW, email_sender=email, push_sender=FakePush())
    assert await run_backfill(db, BACKFILL_NOW + timedelta(hours=1), email_sender=email, push_sender=FakePush()) == {}
    assert len(email.sent) == 2


async def test_backfill_dry_run_claims_nothing(db, make_user):
    await _backfill_users(make_user, db)
    email = FakeEmail()
    assert await run_backfill(db, BACKFILL_NOW, email_sender=email, push_sender=FakePush(), dry_run=True) == {"due": 3}
    assert email.sent == [] and await db.message_log.count_documents({}) == 0


async def test_backfilled_user_gets_nothing_else(db, make_user, monkeypatch):
    user = await make_user(verified_at=BACKFILL_NOW - timedelta(hours=14))  # 20:00 Lagos the day before ship day
    email = FakeEmail()
    await run_backfill(db, BACKFILL_NOW, email_sender=email, push_sender=FakePush())
    # Ship date moved back so even the regular schedule would consider this user
    monkeypatch.setattr(settings, "GROWTH_SHIP_DATE", date(2026, 11, 1))

    for days in range(1, 8):
        await run_once(db, BACKFILL_NOW + timedelta(days=days), email_sender=email, push_sender=FakePush())

    assert email.sent == [(user.email, "Prefer to type it in yourself?")]
    rows = await log_rows(db, user.id)
    assert {k: v["status"] for k, v in rows.items()} == {
        "nudge2_backfill": "sent",
        "welcome": "skipped",
        "nudge1": "skipped",
        "nudge2": "skipped",
    }


async def test_backfill_leaves_users_verified_on_ship_day_to_the_welcome(db, make_user):
    # ship day is 2026-12-01 Lagos; Lagos midnight is 2026-11-30 23:00 UTC
    before = await make_user(verified_at=datetime(2026, 11, 30, 22, 59))
    on_ship_day = await make_user(verified_at=datetime(2026, 11, 30, 23, 0))  # 00:00 Lagos on ship day
    today = await make_user(verified_at=BACKFILL_NOW - timedelta(hours=3))  # 08:00 Lagos on ship day
    old_row_today = await make_user()  # no verified_at; created today
    await db.users.update_one(
        {"_id": ObjectId(old_row_today.id)}, {"$set": {"created_at": BACKFILL_NOW}, "$unset": {"verified_at": ""}}
    )
    email = FakeEmail()

    assert await run_backfill(db, BACKFILL_NOW, email_sender=email, push_sender=FakePush()) == {"sent": 1}

    assert [to for to, _ in email.sent] == [before.email]
    for user in (on_ship_day, today, old_row_today):
        assert await log_rows(db, user.id) == {}


async def test_backfill_without_ship_date_does_nothing(db, make_user, monkeypatch):
    monkeypatch.setattr(settings, "GROWTH_SHIP_DATE", None)
    await make_user(verified_at=BACKFILL_NOW - timedelta(days=3))
    email = FakeEmail()
    assert await run_backfill(db, BACKFILL_NOW, email_sender=email, push_sender=FakePush()) == {}
    assert email.sent == []


async def test_backfill_refuses_outside_send_window_unless_forced(db, make_user):
    user = await make_user(verified_at=BACKFILL_NOW - timedelta(days=3))
    night = datetime(2026, 12, 1, 1, 0)  # 02:00 Lagos
    email = FakeEmail()

    assert await run_backfill(db, night, email_sender=email, push_sender=FakePush()) == {}
    assert email.sent == [] and await db.message_log.count_documents({}) == 0

    # a dry run only counts, so it is allowed
    assert await run_backfill(db, night, email_sender=email, push_sender=FakePush(), dry_run=True) == {"due": 1}

    assert await run_backfill(db, night, email_sender=email, push_sender=FakePush(), force=True) == {"sent": 1}
    assert email.sent == [(user.email, "Prefer to type it in yourself?")]


async def test_backfill_main_refuses_outside_window_and_prints_why(db, make_user, monkeypatch, capsys):
    await make_user(verified_at=BACKFILL_NOW - timedelta(days=3))
    monkeypatch.setattr(settings, "MONGODB_URI", "mongodb://localhost:27017")
    monkeypatch.setattr(settings, "MONGODB_DB_NAME", db.name)

    class _Night(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 1, 1, 0, tzinfo=tz)

    monkeypatch.setattr(nudges, "datetime", _Night)
    await nudges._main(backfill=True, dry_run=False)

    assert "refused, outside the send window" in capsys.readouterr().out
    assert await db.message_log.count_documents({}) == 0


async def test_backfill_opted_out_user_still_gets_push(db, make_user):
    user = await make_user(verified_at=BACKFILL_NOW - timedelta(days=2), growth_email_opt_out=True)
    await PushTokenRepository(db).upsert(user.id, "ExponentPushToken[opt]", "ios")
    email, push = FakeEmail(), FakePush()

    assert await run_backfill(db, BACKFILL_NOW, email_sender=email, push_sender=push) == {"sent": 1}

    assert email.sent == []
    assert [tokens for tokens, _ in push.sent] == [["ExponentPushToken[opt]"]]
    rows = await log_rows(db, user.id)
    assert rows["nudge2_backfill"]["status"] == "sent" and rows["nudge2_backfill"]["channels"] == ["push"]
