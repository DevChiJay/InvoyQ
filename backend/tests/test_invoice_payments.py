"""Payment links: payouts setup, the public pay page, checkout, and the charge.success webhook."""

import asyncio
import hashlib
import hmac
import json
import sys
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from bson import ObjectId

import app.api.v1.pay as pay_module
import app.api.v1.payouts as payouts_module
from app.api.v1.payments import get_paystack_client
from app.core.config import settings
from app.db.indexes import create_collection_indexes
from app.db.indexes_spec import MONGO_INDEXES
from app.main import app
from app.services.invoice_payments import InvoicePaymentService, fee_kobo
from app.services.paystack import PaystackError

SECRET = "sk_test_webhook_secret_for_tests"
PLAN = "PLN_test_pro_ngn"
WEBHOOK = "/v1/payments/webhook/paystack"
SUB = "ACCT_vendor1"


class FakePaystack:
    """Remembers checkouts; ``charges`` overrides what verify answers for a reference."""

    def __init__(self):
        self.initialized, self.charges, self.subaccounts, self.updated = [], {}, [], []
        self.verify_calls = 0
        self.verify_error = None
        self.account_name = "ADA NWOSU"

    async def list_banks(self):
        return [{"name": "Access Bank", "code": "044"}, {"name": "Zenith Bank", "code": "057"}]

    async def resolve_account(self, account_number, bank_code):
        if account_number == "9999999999":
            raise PaystackError("Could not resolve account name", 422)
        return self.account_name

    async def create_subaccount(self, **kw):
        self.subaccounts.append(kw)
        return SUB

    async def update_subaccount(self, code, **kw):
        self.updated.append((code, kw))

    async def initialize_invoice_payment(self, **kw):
        self.initialized.append(kw)
        return {"authorization_url": f"https://checkout.paystack.com/{len(self.initialized)}", "reference": kw["reference"]}

    async def verify(self, reference):
        self.verify_calls += 1
        if self.verify_error:
            raise self.verify_error
        if reference in self.charges:
            return self.charges[reference]
        return {"status": "abandoned", "reference": reference}

    def succeed(self, index=-1, **over):
        kw = self.initialized[index]
        data = {
            "id": 7000 + len(self.charges), "status": "success", "reference": kw["reference"], "amount": kw["amount"],
            "currency": "NGN", "paid_at": "2026-12-22T10:00:00.000Z", "subaccount": {"subaccount_code": kw["subaccount"]},
            "fees_split": {"integration": kw["transaction_charge"]}, "customer": {"email": kw["email"]}, **over,
        }
        self.charges[kw["reference"]] = data
        return data


@pytest.fixture
def paystack():
    return FakePaystack()


@pytest.fixture(autouse=True)
async def setup(db, monkeypatch, app_client, paystack, smtp_outbox):
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", SECRET)
    monkeypatch.setattr(settings, "PAYSTACK_PLAN_CODE_NGN", PLAN)
    monkeypatch.setattr(settings, "PAYMENT_LINKS_ENABLED", True)
    monkeypatch.setattr(settings, "PAYMENT_LINK_FEE_PERCENT", Decimal("1"))
    monkeypatch.setattr(settings, "PAYMENT_LINK_FEE_CAP_KOBO", 100000)
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://web.test")
    monkeypatch.setattr(settings, "SMTP_USER", "u")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "p")
    payouts_module.reset_bank_cache()
    for limiter in (pay_module.view_limiter, pay_module.checkout_limiter, payouts_module.resolve_limiter):
        limiter.requests.clear()
    app.dependency_overrides[get_paystack_client] = lambda: paystack
    # Only the unique indexes this feature relies on: building all of them for every test is slow
    for name in ("invoice_payments", "payout_accounts", "paystack_events", "invoices"):
        await create_collection_indexes(db, name, [i for i in MONGO_INDEXES[name] if i.get("unique")])


@pytest.fixture
def vendor(db, make_user, as_user):
    async def _make(connected=True, **fields):
        user = as_user(await make_user(**{"company_name": "Ada Prints", **fields}))
        if connected:
            await db.payout_accounts.insert_one({
                "user_id": user.id, "subaccount_code": SUB, "bank_code": "044", "bank_name": "Access Bank",
                "account_last4": "1234", "account_name": "ADA NWOSU", "active": True,
            })
        return user
    return _make


@pytest.fixture
def make_invoice(db):
    n = 0

    async def _make(user, total="50000.00", status="sent", client_email="client@example.com", currency="NGN", **extra):
        nonlocal n
        n += 1
        now = datetime.utcnow()
        client = await db.clients.insert_one({
            "user_id": user.id, "name": "Bola", "email": client_email, "phone": "08030000000",
            "created_at": now, "updated_at": now,
        })
        row = await db.invoices.insert_one({
            "user_id": user.id, "client_id": str(client.inserted_id), "number": f"INV-{n}", "status": status,
            "currency": currency, "discount": "0", "subtotal": total, "tax": "0", "total": total, "notes": "private note",
            "items": [{"product_id": None, "description": "Flyers", "quantity": "1", "unit_price": total,
                       "tax_rate": "0", "amount": total}],
            "events": [], "created_at": now, "updated_at": now, **extra,
        })
        return str(row.inserted_id)
    return _make


async def detail(app_client, invoice_id):
    resp = await app_client.get(f"/v1/invoices/{invoice_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()


async def token_for(app_client, invoice_id):
    return (await detail(app_client, invoice_id))["pay_url"].rsplit("/", 1)[1]


async def checkout(app_client, token, **body):
    return await app_client.post(f"/v1/pay/{token}/checkout", json=body)


async def send_webhook(app_client, data, signature=None):
    body = json.dumps({"event": "charge.success", "data": data}).encode()
    sig = signature if signature is not None else hmac.new(SECRET.encode(), body, hashlib.sha512).hexdigest()
    return await app_client.post(WEBHOOK, content=body, headers={"x-paystack-signature": sig})


def text_of(message):
    return next(p for p in message.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()


async def stored(db, invoice_id):
    return await db.invoices.find_one({"_id": ObjectId(invoice_id)})


@pytest.fixture
async def open_checkout(app_client, vendor, make_invoice):
    async def _open(**inv):
        user = await vendor()
        invoice_id = await make_invoice(user, **inv)
        token = await token_for(app_client, invoice_id)
        resp = await checkout(app_client, token)
        assert resp.status_code == 200, resp.text
        return user, invoice_id, token
    return _open


# --- fee -------------------------------------------------------------------------

@pytest.mark.parametrize("amount,pro,expected", [
    (5000000, False, 50000), (10000000, False, 100000), (900000000, False, 100000),
    (12345, False, 123), (5000000, True, 0),
])
def test_fee(amount, pro, expected):
    assert fee_kobo(amount, pro) == expected


# --- payouts -----------------------------------------------------------------------

async def test_connect_resolves_on_the_server_and_never_stores_the_number(app_client, db, vendor, paystack, smtp_outbox):
    user = await vendor(connected=False)
    body = {"bank_code": "044", "account_number": "0123456789"}
    assert (await app_client.post("/v1/payouts/resolve", json=body)).json() == {"account_name": "ADA NWOSU"}

    wrong = await app_client.put("/v1/payouts", json={**body, "account_name": "SOMEONE ELSE"})
    assert wrong.status_code == 409
    assert not paystack.subaccounts

    ok = await app_client.put("/v1/payouts", json={**body, "account_name": "Ada Nwosu"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["connected"] is True and ok.json()["account_last4"] == "6789"
    row = await db.payout_accounts.find_one({"user_id": user.id})
    assert row["subaccount_code"] == SUB and "0123456789" not in json.dumps(row, default=str)
    assert await db.product_events.count_documents({"name": "payouts_connected", "user_id": user.id}) == 1
    assert len(smtp_outbox) == 1 and "0123456789" not in smtp_outbox[0].as_string()

    again = await app_client.put("/v1/payouts", json={"bank_code": "057", "account_number": "1111111111", "account_name": "ADA NWOSU"})
    assert again.status_code == 200
    assert len(paystack.subaccounts) == 1 and paystack.updated[0][0] == SUB  # updated, not duplicated


async def test_resolve_unknown_account_is_a_readable_400(app_client, vendor):
    await vendor(connected=False)
    resp = await app_client.post("/v1/payouts/resolve", json={"bank_code": "044", "account_number": "9999999999"})
    assert resp.status_code == 400 and "account" in resp.json()["detail"].lower()
    bad = await app_client.post("/v1/payouts/resolve", json={"bank_code": "044", "account_number": "12ab"})
    assert bad.status_code == 422


async def test_app_never_hears_about_pro(app_client, vendor):
    await vendor()
    web = (await app_client.get("/v1/payouts", headers={"X-Client-Platform": "web", "user-agent": "Mozilla/5.0"})).json()
    ios = await app_client.get("/v1/payouts", headers={"X-Client-Platform": "ios"})
    assert web["pro_removes_fee"] is True
    assert "pro" not in ios.text.lower() and ios.json()["fee_percent"] == "1"


async def test_disabled_flag_hides_everything(app_client, vendor, make_invoice, monkeypatch):
    user = await vendor()
    invoice_id = await make_invoice(user)
    monkeypatch.setattr(settings, "PAYMENT_LINKS_ENABLED", False)
    assert (await app_client.get("/v1/payouts")).json()["available"] is False
    assert (await app_client.get("/v1/payouts/banks")).status_code == 503
    assert (await detail(app_client, invoice_id))["pay_url"] is None


# --- pay link ------------------------------------------------------------------------

async def test_link_only_for_payable_ngn_invoices_of_connected_vendors(app_client, db, vendor, make_invoice):
    user = await vendor()
    good = await detail(app_client, await make_invoice(user))
    assert good["pay_url"].startswith("https://web.test/pay/") and good["pay_qr"].startswith("data:image/png;base64,")
    assert good["payment_state"] == "unpaid" and Decimal(good["balance_due"]) == 50000
    assert (await detail(app_client, await make_invoice(user, status="draft")))["pay_url"]
    for bad in ({"status": "paid"}, {"status": "cancelled"}, {"currency": "USD"}, {"total": "0"}, {"total": "50"}):
        assert (await detail(app_client, await make_invoice(user, **bad)))["pay_url"] is None, bad
    await db.payout_accounts.update_one({"user_id": user.id}, {"$set": {"active": False}})
    assert (await detail(app_client, await make_invoice(user)))["pay_url"] is None


async def test_payment_fields_cannot_be_set_by_the_vendor(app_client, db, vendor, make_invoice):
    invoice_id = await make_invoice(await vendor())
    resp = await app_client.put(f"/v1/invoices/{invoice_id}", json={"amount_paid_kobo": 999, "pay_token": "x", "payments": [{}]})
    assert resp.status_code == 200
    doc = await stored(db, invoice_id)
    assert not doc.get("amount_paid_kobo") and doc.get("pay_token") != "x" and not doc.get("payments")


async def test_public_page_has_no_private_fields(app_client, vendor, make_invoice):
    user = await vendor(phone="08099999999")
    token = await token_for(app_client, await make_invoice(user))
    resp = await app_client.get(f"/v1/pay/{token}")
    body = resp.json()
    assert body["business_name"] == "Ada Prints" and body["payable"] is True and body["needs_email"] is False
    for secret in (user.email, user.id, "client@example.com", "08030000000", "08099999999", "private note", SUB):
        assert secret not in resp.text
    assert (await app_client.get("/v1/pay/nope")).status_code == 404


# --- checkout ----------------------------------------------------------------------------

async def test_checkout_sends_split_and_ignores_client_amount(app_client, db, vendor, make_invoice, paystack):
    token = await token_for(app_client, await make_invoice(await vendor()))
    resp = await checkout(app_client, token, amount=1)
    assert resp.status_code == 200
    sent = paystack.initialized[0]
    assert (sent["amount"], sent["transaction_charge"], sent["subaccount"]) == (5000000, 50000, SUB)
    assert sent["reference"].startswith("INVPAY-") and sent["callback_url"] == f"https://web.test/pay/{token}"
    assert (await checkout(app_client, token)).json() == resp.json()  # the open checkout is reused
    assert len(paystack.initialized) == 1


async def test_pro_sends_an_explicit_zero_fee(app_client, vendor, make_invoice, paystack):
    token = await token_for(app_client, await make_invoice(await vendor(is_pro=True)))
    await checkout(app_client, token)
    assert paystack.initialized[0]["transaction_charge"] == 0


async def test_no_subaccount_means_no_checkout(app_client, db, vendor, make_invoice, paystack):
    user = await vendor()
    token = await token_for(app_client, await make_invoice(user))
    await db.payout_accounts.update_one({"user_id": user.id}, {"$set": {"active": False}})
    assert (await checkout(app_client, token)).status_code == 409
    assert not paystack.initialized


async def test_email_is_asked_for_when_missing(app_client, vendor, make_invoice, paystack):
    token = await token_for(app_client, await make_invoice(await vendor(), client_email=None))
    assert (await app_client.get(f"/v1/pay/{token}")).json()["needs_email"] is True
    assert (await checkout(app_client, token)).status_code == 400
    assert (await checkout(app_client, token, email="nope")).status_code == 422
    assert (await checkout(app_client, token, email="me@example.com")).status_code == 200
    assert paystack.initialized[0]["email"] == "me@example.com"


# --- webhook ------------------------------------------------------------------------------

async def test_webhook_marks_paid_once_and_notifies_once(app_client, db, open_checkout, paystack, smtp_outbox):
    user, invoice_id, token = await open_checkout()
    data = paystack.succeed()
    for _ in range(3):
        assert (await send_webhook(app_client, data)).status_code == 200
    body = await detail(app_client, invoice_id)
    assert body["status"] == "paid" and body["payment_state"] == "paid" and body["pay_url"] is None
    assert Decimal(body["amount_paid"]) == 50000 and Decimal(body["balance_due"]) == 0
    assert body["paid_at"].startswith("2026-12-22T10:00:00")
    doc = await stored(db, invoice_id)
    assert len(doc["payments"]) == 1 and len([e for e in doc["events"] if e["action"] == "payment_received"]) == 1
    assert len(smtp_outbox) == 1 and smtp_outbox[0]["To"] == user.email
    assert await db.product_events.count_documents({"name": "payment_succeeded"}) == 1
    notices = (await app_client.get("/v1/payouts/notices")).json()["items"]
    assert len(notices) == 1 and notices[0]["invoice_id"] == invoice_id
    await app_client.post("/v1/payouts/notices/seen", json={"references": [notices[0]["reference"]]})
    assert (await app_client.get("/v1/payouts/notices")).json()["items"] == []


@pytest.mark.parametrize("signature", ["", "deadbeef"])
async def test_webhook_bad_signature_changes_nothing(app_client, db, open_checkout, paystack, signature):
    _, invoice_id, _ = await open_checkout()
    before = await stored(db, invoice_id)
    assert (await send_webhook(app_client, paystack.succeed(), signature)).status_code == 401
    assert await stored(db, invoice_id) == before
    assert paystack.verify_calls == 0 and await db.paystack_events.count_documents({}) == 0


@pytest.mark.parametrize("over", [
    {"amount": 100}, {"amount": 5000001}, {"currency": "USD"}, {"reference": "INVPAY-other"},
    {"subaccount": {"subaccount_code": "ACCT_other"}}, {"subaccount": {}},
])
async def test_wrong_charge_never_marks_paid(app_client, db, open_checkout, paystack, over, smtp_outbox):
    _, invoice_id, _ = await open_checkout()
    reference = paystack.initialized[0]["reference"]
    data = paystack.succeed(**over)
    assert (await send_webhook(app_client, {**data, "reference": reference})).status_code == 200
    doc = await stored(db, invoice_id)
    assert doc["status"] == "sent" and not doc.get("payments")
    assert (await db.invoice_payments.find_one({"reference": reference}))["status"] == "mismatch"
    assert not smtp_outbox


async def test_webhook_amount_is_not_trusted_over_verify(app_client, db, open_checkout, paystack):
    _, invoice_id, _ = await open_checkout()
    data = {**paystack.succeed(amount=100), "amount": 5000000}
    await send_webhook(app_client, data)
    assert (await stored(db, invoice_id))["status"] == "sent"


async def test_unknown_reference_is_ignored(app_client, db, vendor, paystack):
    await vendor()
    resp = await send_webhook(app_client, {"id": 1, "reference": "INVPAY-unknown", "status": "success", "amount": 1})
    assert resp.status_code == 200 and paystack.verify_calls == 0


async def test_verify_outage_asks_paystack_to_retry(app_client, db, open_checkout, paystack):
    _, invoice_id, _ = await open_checkout()
    data = paystack.succeed()
    paystack.verify_error = PaystackError("down", 500)
    assert (await send_webhook(app_client, data)).status_code == 503
    assert await db.paystack_events_failed.count_documents({"resolved_at": None}) == 1
    paystack.verify_error = None
    assert (await send_webhook(app_client, data)).status_code == 200
    assert (await stored(db, invoice_id))["status"] == "paid"
    assert await db.paystack_events_failed.count_documents({"resolved_at": None}) == 0


async def test_webhook_races_the_return_page(app_client, db, open_checkout, paystack, smtp_outbox):
    _, invoice_id, token = await open_checkout()
    data = paystack.succeed()
    ref = data["reference"]
    results = await asyncio.gather(*[
        call for _ in range(4) for call in (
            send_webhook(app_client, data), app_client.get(f"/v1/pay/{token}/status", params={"reference": ref}))
    ])
    assert {r.status_code for r in results} == {200}
    doc = await stored(db, invoice_id)
    assert doc["amount_paid_kobo"] == 5000000 and len(doc["payments"]) == 1 and len(smtp_outbox) == 1
    assert await db.product_events.count_documents({"name": "payment_succeeded"}) == 1


async def test_status_is_bound_to_the_invoice(app_client, open_checkout, make_invoice, paystack, db):
    user, _, token = await open_checkout()
    other = await token_for(app_client, await make_invoice(user))
    ref = paystack.succeed()["reference"]
    assert (await app_client.get(f"/v1/pay/{other}/status", params={"reference": ref})).status_code == 404
    assert (await app_client.get(f"/v1/pay/{token}/status", params={"reference": ref})).json()["result"] == "success"


async def test_part_paid_when_the_total_grew(app_client, db, open_checkout, paystack):
    _, invoice_id, token = await open_checkout(status="draft")
    await app_client.put(f"/v1/invoices/{invoice_id}", json={"total": "80000.00"})
    await send_webhook(app_client, paystack.succeed())
    body = await detail(app_client, invoice_id)
    assert body["status"] == "sent" and body["payment_state"] == "part_paid" and Decimal(body["balance_due"]) == 30000
    await checkout(app_client, token)
    assert paystack.initialized[-1]["amount"] == 3000000
    await send_webhook(app_client, paystack.succeed())
    assert (await detail(app_client, invoice_id))["status"] == "paid"


async def test_editing_a_paid_invoice(app_client, open_checkout, paystack):
    _, invoice_id, _ = await open_checkout()
    await send_webhook(app_client, paystack.succeed())
    # A form opened before the payment must not undo it
    stale = await app_client.put(f"/v1/invoices/{invoice_id}", json={"status": "sent", "notes": "x"})
    assert stale.json()["status"] == "paid"
    raised = await app_client.put(f"/v1/invoices/{invoice_id}", json={"status": "paid", "total": "60000.00"})
    assert raised.json()["status"] == "sent" and raised.json()["payment_state"] == "part_paid"
    assert raised.json()["paid_at"] is None


async def test_extra_or_orphan_payment_is_kept_and_reported(app_client, db, open_checkout, paystack, smtp_outbox):
    user, invoice_id, _ = await open_checkout()
    await app_client.put(f"/v1/invoices/{invoice_id}", json={"status": "paid"})
    await send_webhook(app_client, paystack.succeed())
    assert (await db.invoice_payments.find_one({}))["extra"] is True
    assert "already marked as paid" in text_of(smtp_outbox[0])


async def test_payment_for_a_deleted_invoice_is_kept(app_client, db, open_checkout, paystack, smtp_outbox):
    _, invoice_id, _ = await open_checkout()
    await app_client.delete(f"/v1/invoices/{invoice_id}")
    assert (await send_webhook(app_client, paystack.succeed())).status_code == 200
    assert (await db.invoice_payments.find_one({}))["status"] == "success" and len(smtp_outbox) == 1


async def test_mail_failure_does_not_lose_the_payment(app_client, db, open_checkout, paystack, monkeypatch):
    import app.services.invoice_payments as module
    _, invoice_id, _ = await open_checkout()
    monkeypatch.setattr(module.email_service, "send_payment_received", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert (await send_webhook(app_client, paystack.succeed())).status_code == 200
    assert (await stored(db, invoice_id))["status"] == "paid"


async def test_pro_charge_still_takes_the_subscription_path(app_client, db, vendor, paystack):
    user = await vendor()
    data = {"id": 5001, "reference": "inq_1", "status": "success", "amount": settings.PRO_PRICE_NGN_KOBO, "currency": "NGN",
            "paid_at": datetime.utcnow().isoformat() + "Z", "plan": {"plan_code": PLAN},
            "customer": {"email": user.email, "customer_code": "CUS_1"}, "metadata": {}}
    assert (await send_webhook(app_client, data)).status_code == 200
    assert (await db.users.find_one({"_id": ObjectId(user.id)}))["is_pro"] is True
    assert paystack.verify_calls == 0


async def test_opened_is_logged_and_stats_are_counts_only(app_client, db, vendor, make_invoice, monkeypatch):
    user = await vendor()
    token = await token_for(app_client, await make_invoice(user))
    assert (await app_client.post(f"/v1/pay/{token}/opened")).status_code == 204
    monkeypatch.setattr(settings, "STATS_API_TOKEN", "stats")
    resp = await app_client.get("/v1/stats/overview", headers={"Authorization": "Bearer stats"})
    assert resp.json()["payment_links"] == {"payouts_connected": 0, "links_opened": 1, "payments_succeeded": 0}


async def test_emailed_invoice_carries_the_pay_link(app_client, vendor, make_invoice, smtp_outbox, monkeypatch):
    # WeasyPrint needs system libraries (Pango) that a dev machine may lack: capture the PDF's HTML instead.
    rendered = []

    class FakeHTML:
        def __init__(self, string):
            rendered.append(string)

        def write_pdf(self, **kw):
            return b"%PDF-fake"

    monkeypatch.setitem(sys.modules, "weasyprint", SimpleNamespace(HTML=FakeHTML, CSS=None))
    monkeypatch.setitem(sys.modules, "weasyprint.text", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "weasyprint.text.fonts", SimpleNamespace(FontConfiguration=lambda: None))
    invoice_id = await make_invoice(await vendor())
    url = (await detail(app_client, invoice_id))["pay_url"]
    assert (await app_client.post(f"/v1/invoices/{invoice_id}/send", json={})).status_code == 200
    parts = {p.get_content_type(): p.get_payload(decode=True) for p in smtp_outbox[0].walk() if not p.is_multipart()}
    assert url in parts["text/html"].decode() and url in parts["text/plain"].decode()
    assert f'href="{url}"' in rendered[0] and "data:image/png;base64," in rendered[0]
    assert b"%PDF-fake" in parts.values()


async def test_failed_event_script_handles_invoice_payments(db, open_checkout, app_client, paystack):
    from scripts.apply_failed_paystack_event import run
    user, invoice_id, _ = await open_checkout()
    data = paystack.succeed()
    paystack.verify_error = PaystackError("down", 500)
    await send_webhook(app_client, data)
    paystack.verify_error = None
    key = f"charge.success:{data['id']}"
    assert (await run(db, key, paystack=paystack))["user_id"] == user.id
    assert (await stored(db, invoice_id))["status"] == "sent"
    assert (await run(db, key, apply=True, paystack=paystack))["applied"] is True
    assert (await stored(db, invoice_id))["status"] == "paid"
