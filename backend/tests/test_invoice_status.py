"""Invoice statuses: every change, overdue in Lagos time, stock, and which totals each status counts in."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from bson import ObjectId

import app.repositories.invoice_repository as repo_module
from app.db.mongo import mongodb
from app.api.v1.invoices import email_send_rate_limiter
from app.repositories.invoice_repository import lagos_today
from test_invoice_payments import (  # noqa: F401  (fixtures)
    checkout, detail, make_invoice, paystack, send_webhook, setup, stored, token_for, vendor,
)

TODAY = lagos_today()


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch, mongo_client):
    monkeypatch.setattr(mongodb, "client", mongo_client)  # creating an invoice opens a transaction
    email_send_rate_limiter.requests.clear()


@pytest.fixture
def client_of(db):
    async def _make(user, email="client@example.com"):
        now = datetime.utcnow()
        row = await db.clients.insert_one({"user_id": user.id, "name": "Bola", "email": email, "created_at": now, "updated_at": now})
        return str(row.inserted_id)
    return _make


@pytest.fixture
def create(app_client, client_of):
    """Create an invoice the way the apps do."""
    async def _create(user, **body):
        payload = {
            "client_id": await client_of(user), "subtotal": "50000", "tax": "0", "total": "50000",
            "items": [{"description": "Flyers", "quantity": "1", "unit_price": "50000"}], **body,
        }
        resp = await app_client.post("/v1/invoices", json=payload)
        assert resp.status_code == 201, resp.text
        return resp.json()
    return _create


@pytest.fixture
def product(db):
    async def _make(user, stock=10):
        now = datetime.utcnow()
        row = await db.products.insert_one({
            "user_id": user.id, "sku": f"P-{ObjectId()}", "name": "Mug", "unit_price": "5000", "tax_rate": "0", "currency": "NGN",
            "quantity_available": stock, "is_active": True, "created_at": now, "updated_at": now,
        })
        return str(row.inserted_id)
    return _make


async def act(app_client, invoice_id, action):
    return await app_client.post(f"/v1/invoices/{invoice_id}/status", json={"action": action})


async def moved(app_client, invoice_id, action):
    resp = await act(app_client, invoice_id, action)
    assert resp.status_code == 200, resp.text
    return resp.json()["status"]


async def refused(app_client, invoice_id, action):
    resp = await act(app_client, invoice_id, action)
    return resp.status_code == 409 and bool(resp.json()["detail"])


async def stock_of(db, product_id):
    return (await db.products.find_one({"_id": ObjectId(product_id)}))["quantity_available"]


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


# --- creating ----------------------------------------------------------------------

async def test_new_invoice_is_a_draft_and_the_switch_saves_it_as_paid(vendor, create):
    user = await vendor()
    draft = await create(user)
    assert draft["status"] == "draft" and draft["pay_url"] is None
    assert (await create(user, status="paid"))["status"] == "paid"


@pytest.mark.parametrize("status", ["draft", "sent", "paid", "overdue", "cancelled"])
async def test_older_apps_can_still_send_any_status(app_client, vendor, create, status):
    user = await vendor()
    assert (await create(user, status=status))["status"] == status
    other = await create(user)
    resp = await app_client.put(f"/v1/invoices/{other['id']}", json={"status": status})
    assert resp.status_code == 200 and resp.json()["status"] == status


async def test_unknown_status_is_refused_and_null_is_ignored(app_client, vendor, create):
    invoice = await create(await vendor())
    assert (await app_client.put(f"/v1/invoices/{invoice['id']}", json={"status": "banana"})).status_code == 422
    kept = await app_client.put(f"/v1/invoices/{invoice['id']}", json={"status": None, "notes": "x"})
    assert kept.json()["status"] == "draft"


# --- sharing -------------------------------------------------------------------------

async def test_share_makes_a_draft_sent_with_a_live_link(app_client, vendor, create):
    invoice = await create(await vendor())
    resp = await act(app_client, invoice["id"], "share")
    body = resp.json()
    assert body["status"] == "sent" and body["pay_url"] and body["pay_qr"]
    token = body["pay_url"].rsplit("/", 1)[1]
    assert (await app_client.get(f"/v1/pay/{token}")).json()["payable"] is True
    assert (await checkout(app_client, token)).status_code == 200


async def test_looking_at_a_draft_changes_nothing(app_client, vendor, create):
    invoice = await create(await vendor())
    for _ in range(2):
        body = await detail(app_client, invoice["id"])
        assert body["status"] == "draft" and body["pay_url"] is None


@pytest.mark.parametrize("status", ["sent", "overdue", "paid"])
async def test_sharing_again_keeps_the_status(app_client, vendor, create, status):
    invoice = await create(await vendor(), status=status)
    assert await moved(app_client, invoice["id"], "share") == status


async def test_undo_share_turns_the_link_off(app_client, vendor, create):
    invoice = await create(await vendor())
    token = (await act(app_client, invoice["id"], "share")).json()["pay_url"].rsplit("/", 1)[1]
    body = (await act(app_client, invoice["id"], "undo_share")).json()
    assert body["status"] == "draft" and body["pay_url"] is None
    assert (await app_client.get(f"/v1/pay/{token}")).json()["payable"] is False
    assert (await checkout(app_client, token)).status_code == 409


async def test_undo_share_is_refused_once_the_client_started_paying(app_client, vendor, create, paystack):
    invoice = await create(await vendor())
    token = (await act(app_client, invoice["id"], "share")).json()["pay_url"].rsplit("/", 1)[1]
    await checkout(app_client, token)
    assert await refused(app_client, invoice["id"], "undo_share")
    await send_webhook(app_client, paystack.succeed())
    assert await refused(app_client, invoice["id"], "undo_share")


async def test_email_sends_a_live_link(app_client, vendor, create, smtp_outbox):
    invoice = await create(await vendor())
    assert (await app_client.post(f"/v1/invoices/{invoice['id']}/send", json={})).status_code == 200
    body = await detail(app_client, invoice["id"])
    assert body["status"] == "sent"
    html = "".join(p.get_payload(decode=True).decode() for p in smtp_outbox[0].walk() if p.get_content_type() == "text/html")
    assert body["pay_url"] in html


@pytest.mark.parametrize("status,after", [("draft", "draft"), ("sent", "sent")])
async def test_failed_email_leaves_the_status_alone(app_client, vendor, create, monkeypatch, status, after):
    import app.services.email as email_module

    def broken(*args, **kwargs):
        raise OSError("mail server down")
    monkeypatch.setattr(email_module.smtplib, "SMTP", broken)
    monkeypatch.setattr(email_module.smtplib, "SMTP_SSL", broken)
    invoice = await create(await vendor(), status=status)
    assert (await app_client.post(f"/v1/invoices/{invoice['id']}/send", json={})).status_code == 500
    assert (await detail(app_client, invoice["id"]))["status"] == after


async def test_reminder_no_longer_pretends(app_client, vendor, create):
    invoice = await create(await vendor())
    assert (await app_client.post("/v1/send-reminder", params={"invoice_id": invoice["id"]})).status_code == 501
    assert (await detail(app_client, invoice["id"]))["status"] == "draft"


# --- overdue ---------------------------------------------------------------------------

@pytest.mark.parametrize("due,expected", [(-1, "overdue"), (0, "sent"), (1, "sent"), (None, "sent")])
async def test_sent_becomes_overdue_the_day_after_the_due_date(app_client, vendor, create, due, expected):
    invoice = await create(await vendor(), due_date=None if due is None else day(due))
    assert await moved(app_client, invoice["id"], "share") == expected


async def test_overdue_follows_lagos_midnight(app_client, vendor, create, monkeypatch):
    invoice = await create(await vendor(), due_date="2026-12-10")
    await app_client.put(f"/v1/invoices/{invoice['id']}", json={"due_date": "2099-01-01", "status": "sent"})

    class Clock(datetime):
        utc = None

        @classmethod
        def now(cls, tz=None):
            return cls.utc.astimezone(tz)
    from datetime import timezone
    monkeypatch.setattr(repo_module, "datetime", Clock)
    Clock.utc = datetime(2099, 1, 1, 22, 59, tzinfo=timezone.utc)  # 23:59 in Lagos, still the due date
    assert (await detail(app_client, invoice["id"]))["status"] == "sent"
    Clock.utc = datetime(2099, 1, 1, 23, 0, tzinfo=timezone.utc)  # midnight in Lagos
    body = await detail(app_client, invoice["id"])
    assert body["status"] == "overdue" and body["pay_url"]


async def test_every_reader_sees_overdue(app_client, db, vendor, create):
    user = await vendor()
    for path, read in (
        ("/v1/invoices?status=overdue", lambda b: b["total"]),
        ("/v1/invoices/stats", lambda b: b["stats"]["overdue_count"]),
        (f"/v1/stats/monthly?month={TODAY.month}&year={TODAY.year}", lambda b: b["stats"]["status_counts"].get("overdue")),
    ):
        await db.invoices.delete_many({})
        invoice = await create(user, status="sent", due_date=day(5), issued_date=day(0))
        await db.invoices.update_one({"_id": ObjectId(invoice["id"])}, {"$set": {"due_date": datetime(2026, 1, 1)}})
        assert read((await app_client.get(path)).json()) == 1, path


@pytest.mark.parametrize("status", ["draft", "paid", "cancelled"])
async def test_only_sent_becomes_overdue(app_client, vendor, create, status):
    invoice = await create(await vendor(), status=status, due_date=day(-5))
    assert (await detail(app_client, invoice["id"]))["status"] == status


async def test_existing_invoices_keep_their_status_and_stock(app_client, db, vendor, make_invoice, product):
    user = await vendor()
    mug = await product(user)
    line = {"items": [{"product_id": mug, "description": "Mug", "quantity": "2", "unit_price": "5000", "tax_rate": "0", "amount": "10000"}]}
    for status in ("draft", "sent", "paid", "overdue", "cancelled"):
        invoice_id = await make_invoice(user, status=status, due_date=datetime(2026, 1, 1), **line)
        before = await stored(db, invoice_id)
        await detail(app_client, invoice_id)
        await app_client.get("/v1/invoices")
        assert {k: v for k, v in (await stored(db, invoice_id)).items() if k != "pay_token"} == before
    # Their stock left when they were created, so nothing moves now
    sent = await make_invoice(user, status="draft", **line)
    await moved(app_client, sent, "share")
    await moved(app_client, sent, "cancel")
    assert await stock_of(db, mug) == 10


async def test_a_later_due_date_makes_it_sent_again(app_client, vendor, create):
    user = await vendor()
    for due in (day(3), None):
        invoice = await create(user, status="sent", due_date=day(-1))
        assert (await detail(app_client, invoice["id"]))["status"] == "overdue"
        still = await app_client.put(f"/v1/invoices/{invoice['id']}", json={"due_date": day(-2)})
        assert still.json()["status"] == "overdue"
        resp = await app_client.put(f"/v1/invoices/{invoice['id']}", json={"due_date": due, "status": "overdue"})
        assert resp.json()["status"] == "sent" and resp.json()["due_date"] == due


# --- paid and cancelled --------------------------------------------------------------------

@pytest.mark.parametrize("status", ["draft", "sent", "overdue"])
async def test_mark_as_paid_and_back(app_client, vendor, create, status):
    invoice = await create(await vendor(), status="draft" if status == "draft" else "sent", due_date=day(-1 if status == "overdue" else 5))
    paid = (await act(app_client, invoice["id"], "mark_paid")).json()
    assert paid["status"] == "paid" and paid["paid_at"] and paid["pay_url"] is None
    back = (await act(app_client, invoice["id"], "mark_unpaid")).json()
    assert back["status"] == status and back["paid_at"] is None


async def test_created_as_paid_by_mistake_goes_back_to_draft(app_client, vendor, create):
    invoice = await create(await vendor(), status="paid")
    assert await moved(app_client, invoice["id"], "mark_unpaid") == "draft"


async def test_confirmed_payment_makes_it_paid_for_good(app_client, vendor, create, paystack):
    invoice = await create(await vendor(), status="sent")
    await checkout(app_client, invoice["pay_url"].rsplit("/", 1)[1])
    await send_webhook(app_client, paystack.succeed())
    assert (await detail(app_client, invoice["id"]))["status"] == "paid"
    assert await refused(app_client, invoice["id"], "mark_unpaid")
    assert await refused(app_client, invoice["id"], "cancel")


@pytest.mark.parametrize("status", ["draft", "sent", "overdue"])
async def test_cancel_and_reopen(app_client, vendor, create, status):
    invoice = await create(await vendor(), status="draft" if status == "draft" else "sent", due_date=day(-1 if status == "overdue" else 5))
    cancelled = (await act(app_client, invoice["id"], "cancel")).json()
    assert cancelled["status"] == "cancelled" and cancelled["pay_url"] is None
    for action in ("share", "mark_paid", "undo_share", "mark_unpaid"):
        assert await refused(app_client, invoice["id"], action), action
    assert (await app_client.post(f"/v1/invoices/{invoice['id']}/send", json={})).status_code == 409
    assert await moved(app_client, invoice["id"], "reopen") == status


async def test_a_paid_invoice_is_not_cancelled_directly(app_client, vendor, create):
    invoice = await create(await vendor(), status="paid")
    assert await refused(app_client, invoice["id"], "cancel")


async def test_other_users_invoices_and_unknown_actions(app_client, vendor, create, make_user, as_user):
    invoice = await create(await vendor())
    assert (await act(app_client, invoice["id"], "explode")).status_code == 422
    as_user(await make_user())
    assert (await act(app_client, invoice["id"], "share")).status_code == 404


# --- totals -----------------------------------------------------------------------------------

async def test_totals_count_paid_as_revenue_and_sent_plus_overdue_as_owed(app_client, vendor, create, paystack):
    user = await vendor()
    amounts = {"draft": "1", "sent": "20000", "paid": "300", "overdue": "4000", "cancelled": "50"}
    for status, total in amounts.items():
        await create(user, status=status, subtotal=total, total=total, issued_date=day(0), due_date=day(5))
    stats = (await app_client.get("/v1/invoices/stats")).json()["stats"]
    assert Decimal(stats["total_revenue"]) == Decimal(stats["paid_amount"]) == 300
    assert Decimal(stats["owed_amount"]) == 24000 and stats["owed_count"] == 2 and stats["total_count"] == 5
    assert Decimal(stats["pending_amount"]) == 20000 and Decimal(stats["overdue_amount"]) == 4000
    month = (await app_client.get(f"/v1/stats/monthly?month={TODAY.month}&year={TODAY.year}")).json()["stats"]
    assert Decimal(month["total_revenue"]) == 300 and (month["paid_invoices"], month["unpaid_invoices"]) == (1, 2)


async def test_part_paid_invoice_owes_only_the_rest(app_client, vendor, create, paystack):
    invoice = await create(await vendor(), status="sent")
    await checkout(app_client, invoice["pay_url"].rsplit("/", 1)[1])
    await app_client.put(f"/v1/invoices/{invoice['id']}", json={"total": "80000"})
    await send_webhook(app_client, paystack.succeed())
    stats = (await app_client.get("/v1/invoices/stats")).json()["stats"]
    assert Decimal(stats["owed_amount"]) == 30000 and Decimal(stats["total_revenue"]) == 0


# --- stock -------------------------------------------------------------------------------------

async def test_stock_follows_the_status(app_client, db, vendor, create, product):
    user = await vendor()
    mug = await product(user)
    invoice = await create(user, items=None, product_items=[{"product_id": mug, "quantity": "3"}])
    steps = [
        (None, 10), ("share", 7), ("share", 7), ("undo_share", 10), ("share", 7), ("mark_paid", 7),
        ("mark_unpaid", 7), ("cancel", 10), ("reopen", 7), ("cancel", 10), ("cancel", 10),
    ]
    for action, expected in steps:
        if action:
            await moved(app_client, invoice["id"], action)
        assert await stock_of(db, mug) == expected, action


@pytest.mark.parametrize("status,left", [("draft", 10), ("cancelled", 10), ("sent", 7), ("paid", 7), ("overdue", 7)])
async def test_stock_when_created_with_a_status(db, vendor, create, product, status, left):
    user = await vendor()
    mug = await product(user)
    await create(user, status=status, items=None, product_items=[{"product_id": mug, "quantity": "3"}])
    assert await stock_of(db, mug) == left


async def test_stock_moves_for_older_apps_too(app_client, db, vendor, create, product):
    user = await vendor()
    mug = await product(user)
    invoice = await create(user, items=None, product_items=[{"product_id": mug, "quantity": "3"}])
    for status, left in (("sent", 7), ("paid", 7), ("cancelled", 10)):
        await app_client.put(f"/v1/invoices/{invoice['id']}", json={"status": status})
        assert await stock_of(db, mug) == left, status


async def test_only_what_was_taken_goes_back(app_client, db, vendor, create, product):
    user = await vendor()
    scarce, mug = await product(user, stock=1), await product(user)
    invoice = await create(user, items=None, product_items=[
        {"product_id": scarce, "quantity": "3"}, {"product_id": mug, "quantity": "2"},
    ])
    await moved(app_client, invoice["id"], "share")
    assert (await stock_of(db, scarce), await stock_of(db, mug)) == (1, 8)
    await moved(app_client, invoice["id"], "cancel")
    assert (await stock_of(db, scarce), await stock_of(db, mug)) == (1, 10)


async def test_stock_is_taken_once_when_two_changes_race(app_client, db, vendor, create, product):
    import asyncio
    user = await vendor()
    mug = await product(user)
    invoice = await create(user, items=None, product_items=[{"product_id": mug, "quantity": "3"}])
    await asyncio.gather(*(act(app_client, invoice["id"], "share") for _ in range(4)))
    assert await stock_of(db, mug) == 7 and (await stored(db, invoice["id"]))["status"] == "sent"


async def test_payment_after_undo_still_counts(app_client, db, vendor, create, product, paystack):
    """A checkout already open when an older app sends it back to draft: paid, and stock taken."""
    user = await vendor()
    mug = await product(user)
    invoice = await create(user, status="sent", items=None, product_items=[{"product_id": mug, "quantity": "3"}])
    await checkout(app_client, invoice["pay_url"].rsplit("/", 1)[1])
    await app_client.put(f"/v1/invoices/{invoice['id']}", json={"status": "draft"})
    assert await stock_of(db, mug) == 10
    await send_webhook(app_client, paystack.succeed())
    assert (await detail(app_client, invoice["id"]))["status"] == "paid" and await stock_of(db, mug) == 7
