"""Payment links: payouts setup, the public pay page, checkout, and the charge.success webhook."""

import asyncio
import hashlib
import hmac
import json
import sys
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

import app.api.v1.pay as pay_module
import app.api.v1.payouts as payouts_module
from app.api.v1.payments import get_paystack_client
from app.core.config import settings
from app.dependencies.auth import get_current_admin_user
from app.db.indexes import create_collection_indexes
from app.db.indexes_spec import MONGO_INDEXES
from app.main import app
from app.services.invoice_payments import InvoicePaymentService, fee_kobo
from app.services.paystack import PaystackClient, PaystackError

SECRET = "sk_test_webhook_secret_for_tests"
PLAN = "PLN_test_pro_ngn"
WEBHOOK = "/v1/payments/webhook/paystack"
SUB = "ACCT_vendor1"
TEAM = "team@invoyq.test"
NUMBER = "0123456789"


class FakePaystack:
    """Remembers checkouts; ``charges`` overrides what verify answers for a reference."""

    def __init__(self):
        self.initialized, self.charges, self.created = [], {}, []
        self.subaccounts = {}  # code -> what GET /subaccount answers, or an error to raise
        self.lookup_error = None
        self.verify_calls = 0
        self.verify_error = None
        self.account_name = "ADA NWOSU"

    async def list_banks(self):
        return [{"name": "Access Bank", "code": "044", "id": 1}, {"name": "Zenith Bank", "code": "057", "id": 21}]

    async def resolve_account(self, account_number, bank_code):
        if self.lookup_error:
            raise self.lookup_error
        if account_number == "9999999999":
            raise PaystackError("Could not resolve account name", 422)
        return self.account_name

    async def create_subaccount(self, **kw):
        self.created.append(kw)
        self.has_subaccount("ACCT_auto1", kw["account_number"])
        return "ACCT_auto1"

    def has_subaccount(self, code, number, **over):
        self.subaccounts[code] = {
            "subaccount_code": code, "domain": "test", "active": True, "bank": 1, "settlement_bank": "Access Bank",
            "account_number": number, "account_name": "ADA NWOSU", **over,
        }

    async def fetch_subaccount(self, code):
        found = self.subaccounts.get(code, PaystackError("not found", 404))
        if isinstance(found, Exception):
            raise found
        return found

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
    monkeypatch.setattr(settings, "PAYOUT_AUTO_CREATE", False)
    monkeypatch.setattr(settings, "PAYOUT_ALERT_EMAIL", TEAM)


@pytest.fixture
def vendor(db, make_user, as_user):
    async def _make(connected=True, **fields):
        user = as_user(await make_user(**{"company_name": "Ada Prints", **fields}))
        if connected:
            await db.payout_accounts.insert_one({
                "user_id": user.id, "subaccount_code": SUB, "codes": [SUB], "mode": "test", "bank_code": "044", "bank_name": "Access Bank",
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

@pytest.fixture
def admin(make_user):
    """Admin calls, whoever is signed in."""
    async def _call(app_client, method, path, **json_body):
        boss = await make_user(is_admin=True)
        app.dependency_overrides[get_current_admin_user] = lambda: boss
        try:
            return await app_client.request(method, f"/v1/admin/payouts{path}", json=json_body or None)
        finally:
            app.dependency_overrides.pop(get_current_admin_user)
    return _call


async def submit(app_client, number=NUMBER, bank="044", name="ADA NWOSU"):
    return await app_client.put("/v1/payouts", json={"bank_code": bank, "account_number": number, "account_name": name})


async def request_id(db, user):
    return (await db.payout_accounts.find_one({"user_id": user.id}))["request"]["id"]


async def approve(app_client, db, admin, user, code, **extra):
    body = {"request_id": await request_id(db, user), "subaccount_code": code, **extra}
    return await admin(app_client, "POST", f"/{user.id}/approve", **body)


async def test_submitting_waits_for_approval_and_hides_the_number(app_client, db, vendor, make_invoice, paystack, smtp_outbox, admin):
    user = await vendor(connected=False)
    invoice_id = await make_invoice(user)
    assert (await app_client.get("/v1/payouts")).json()["status"] == "not_set_up"
    assert (await submit(app_client, name="SOMEONE ELSE")).status_code == 409

    resp = await submit(app_client, name="Ada Nwosu")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["status"], body["account"], body["request"]["account_last4"]) == ("pending", None, "6789")
    assert NUMBER not in resp.text and not paystack.created
    assert (await detail(app_client, invoice_id))["pay_url"] is None

    # Owner and team are told; neither email has the full number
    assert sorted(m["To"] for m in smtp_outbox) == sorted([user.email, TEAM])
    team = next(text_of(m) for m in smtp_outbox if m["To"] == TEAM)
    assert all(x in team for x in (user.email, "Ada Prints", "Access Bank", "6789")) and "ADA NWOSU" not in team
    assert all(NUMBER not in text_of(m) and NUMBER not in m.as_string() for m in smtp_outbox)

    row = (await admin(app_client, "GET", "")).json()["items"][0]
    assert row["request"]["account_number"] == NUMBER and row["request"]["name_checked"] is True


async def test_admin_payouts_are_for_admins(app_client, vendor):
    user = await vendor()
    assert (await app_client.get("/v1/admin/payouts")).status_code == 403
    for path, body in (("approve", {"request_id": "x", "subaccount_code": SUB}), ("needs-fixing", {"request_id": "x", "reason": "bad"}), ("off", {})):
        assert (await app_client.post(f"/v1/admin/payouts/{user.id}/{path}", json=body)).status_code == 403


async def test_name_is_typed_when_the_lookup_is_down(app_client, db, vendor, paystack):
    user = await vendor(connected=False)
    paystack.lookup_error = PaystackError("daily limit", 429)
    resp = await app_client.post("/v1/payouts/resolve", json={"bank_code": "044", "account_number": NUMBER})
    assert resp.status_code == 200 and resp.json() == {"account_name": None}
    assert (await submit(app_client, name="Ada  Typed")).json()["request"]["account_name"] == "Ada Typed"
    assert (await db.payout_accounts.find_one({"user_id": user.id}))["request"]["name_checked"] is False


async def test_payment_refused_while_pending(app_client, db, vendor, make_invoice, paystack):
    user = await vendor(connected=False)
    await submit(app_client)
    invoice_id = await make_invoice(user, pay_token="tok-pending")
    assert (await app_client.get("/v1/pay/tok-pending")).json()["payable"] is False
    assert (await checkout(app_client, "tok-pending")).status_code == 409
    await db.payout_accounts.update_one({"user_id": user.id}, {"$set": {"request.status": "needs_fixing"}})
    assert (await checkout(app_client, "tok-pending")).status_code == 409
    assert not paystack.initialized and (await detail(app_client, invoice_id))["pay_qr"] is None


async def test_approval_activates_and_erases_the_number(app_client, db, vendor, make_invoice, paystack, admin, smtp_outbox):
    user = await vendor(connected=False)
    await submit(app_client)
    paystack.has_subaccount("ACCT_new1", NUMBER)
    smtp_outbox.clear()
    resp = await approve(app_client, db, admin, user, " ACCT_new1 ")
    assert resp.status_code == 200, resp.text
    row = await db.payout_accounts.find_one({"user_id": user.id})
    assert (row["subaccount_code"], row["mode"], row["checked_with_paystack"]) == ("ACCT_new1", "test", True)
    assert "request" not in row and NUMBER not in json.dumps(row, default=str)
    assert (await app_client.get("/v1/payouts")).json()["status"] == "active"
    assert [m["To"] for m in smtp_outbox] == [user.email]
    assert await db.product_events.count_documents({"name": "payouts_connected", "user_id": user.id}) == 1

    token = await token_for(app_client, await make_invoice(user))
    assert (await checkout(app_client, token)).status_code == 200
    assert paystack.initialized[0]["subaccount"] == "ACCT_new1"


@pytest.mark.parametrize("over,word", [
    ({"account_number": "1111111111"}, "account number"),
    ({"account_number": "******1111"}, "account number"),
    ({"bank": 21, "settlement_bank": "Zenith Bank"}, "bank"),
    ({"domain": "live"}, "live"),
    ({"active": False}, "switched off"),
])
async def test_approval_refused_on_mismatch_even_when_confirmed(app_client, db, vendor, paystack, admin, over, word, caplog):
    user = await vendor(connected=False)
    await submit(app_client)
    paystack.has_subaccount("ACCT_new1", NUMBER, **over)
    with caplog.at_level("DEBUG"):
        resp = await approve(app_client, db, admin, user, "ACCT_new1", confirmed=True)
    assert resp.status_code == 409 and resp.json()["code"] == "mismatch" and word in resp.json()["detail"]
    row = await db.payout_accounts.find_one({"user_id": user.id})
    assert row["active"] is False and "codes" not in row and row["request"]["account_number"] == NUMBER
    assert NUMBER not in caplog.text


async def test_unfetchable_subaccount_needs_a_hand_check(app_client, db, vendor, paystack, admin):
    user = await vendor(connected=False)
    await submit(app_client)
    assert (await approve(app_client, db, admin, user, "ACCT_none", confirmed=True)).json()["code"] == "refused"  # 404
    assert (await approve(app_client, db, admin, user, "../bank")).status_code == 409

    paystack.subaccounts["ACCT_new1"] = PaystackError("forbidden", 403)
    first = await approve(app_client, db, admin, user, "ACCT_new1")
    assert first.status_code == 409 and first.json()["code"] == "needs_confirmation"
    assert first.json()["details"]["submitted"]["account_number"] == NUMBER
    assert (await app_client.get("/v1/payouts")).json()["status"] == "pending"
    assert (await approve(app_client, db, admin, user, "ACCT_new1", confirmed=True)).status_code == 200
    assert (await db.payout_accounts.find_one({"user_id": user.id}))["checked_with_paystack"] is False


async def test_one_code_never_belongs_to_two_users(app_client, db, vendor, paystack, admin):
    await vendor()  # has SUB
    user = await vendor(connected=False)
    await submit(app_client)
    paystack.has_subaccount(SUB, NUMBER)
    resp = await approve(app_client, db, admin, user, SUB)
    assert resp.status_code == 409 and "another user" in resp.json()["detail"]
    # The database refuses too, whatever the code above does
    with pytest.raises(DuplicateKeyError):
        await db.payout_accounts.update_one({"user_id": user.id}, {"$addToSet": {"codes": SUB}})


async def test_bank_change_keeps_the_old_account_until_approved(app_client, db, vendor, make_invoice, paystack, admin):
    user = await vendor()
    token = await token_for(app_client, await make_invoice(user))
    body = (await submit(app_client)).json()
    assert (body["status"], body["account"]["account_last4"], body["request"]["account_last4"]) == ("active", "1234", "6789")
    stale = await request_id(db, user)

    await admin(app_client, "POST", f"/{user.id}/needs-fixing", request_id=stale, reason="The name is not yours")
    body = (await app_client.get("/v1/payouts")).json()
    assert (body["status"], body["request"]["status"], body["reason"]) == ("active", "needs_fixing", "The name is not yours")
    await checkout(app_client, token)
    assert paystack.initialized[-1]["subaccount"] == SUB

    await submit(app_client, number="2222222222")
    paystack.has_subaccount("ACCT_new1", "2222222222")
    old = await admin(app_client, "POST", f"/{user.id}/approve", request_id=stale, subaccount_code="ACCT_new1")
    assert old.status_code == 409  # the page the admin had open is out of date
    assert (await approve(app_client, db, admin, user, "ACCT_new1")).status_code == 200
    await checkout(app_client, token)
    assert paystack.initialized[-1]["subaccount"] == "ACCT_new1"
    assert (await db.payout_accounts.find_one({"user_id": user.id}))["codes"] == [SUB, "ACCT_new1"]  # SUB stays theirs


async def test_needs_fixing_and_switch_off(app_client, db, vendor, make_invoice, paystack, admin):
    user = await vendor(connected=False)
    await submit(app_client)
    assert (await admin(app_client, "POST", f"/{user.id}/needs-fixing", request_id=await request_id(db, user), reason="Wrong bank")).status_code == 204
    body = (await app_client.get("/v1/payouts")).json()
    assert (body["status"], body["reason"]) == ("needs_fixing", "Wrong bank")
    assert (await submit(app_client)).json()["status"] == "pending"

    paystack.has_subaccount("ACCT_new1", NUMBER)
    await approve(app_client, db, admin, user, "ACCT_new1")
    token = await token_for(app_client, await make_invoice(user))
    assert (await admin(app_client, "POST", f"/{user.id}/off", reason="Your bank rejected a payment")).status_code == 204
    body = (await app_client.get("/v1/payouts")).json()
    assert (body["status"], body["reason"]) == ("needs_fixing", "Your bank rejected a payment")
    assert (await checkout(app_client, token)).status_code == 409 and not paystack.initialized
    await submit(app_client)
    await admin(app_client, "POST", f"/{user.id}/needs-fixing", request_id=await request_id(db, user), reason="Older reason")
    await admin(app_client, "POST", f"/{user.id}/off", reason="Newer reason")
    assert (await app_client.get("/v1/payouts")).json()["reason"] == "Newer reason"


async def test_code_from_the_other_mode_is_never_used(app_client, db, vendor, make_invoice, paystack, monkeypatch):
    user = await vendor()
    token = await token_for(app_client, await make_invoice(user))
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", "sk_live_not_a_real_key")
    assert (await checkout(app_client, token)).status_code == 409
    assert (await app_client.get("/v1/payouts")).json()["status"] == "not_set_up" and not paystack.initialized


async def test_auto_create_only_when_switched_on(app_client, db, vendor, paystack, monkeypatch):
    monkeypatch.setattr(settings, "PAYOUT_AUTO_CREATE", True)
    await vendor(connected=False)
    assert (await submit(app_client)).json()["status"] == "active" and len(paystack.created) == 1

    async def refused(**kw):
        raise PaystackError("We cannot add subaccount at the moment", 403)
    paystack.create_subaccount = refused
    await vendor(connected=False)
    assert (await submit(app_client)).json()["status"] == "pending"


async def test_account_number_is_not_logged_by_the_http_client(caplog):
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"status": True, "data": {"account_name": "ADA"}}))
    with caplog.at_level("INFO"):
        assert await PaystackClient(SECRET, "https://paystack.test", transport).resolve_account(NUMBER, "044") == "ADA"
    assert NUMBER not in caplog.text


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
    assert (await detail(app_client, await make_invoice(user, status="overdue")))["pay_url"]
    for bad in ({"status": "draft"}, {"status": "paid"}, {"status": "cancelled"}, {"currency": "USD"}, {"total": "0"}, {"total": "50"}):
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
    # The team is alerted once, the vendor is not told they were paid
    await send_webhook(app_client, {**data, "reference": reference})
    assert [m["To"] for m in smtp_outbox] == [TEAM] and reference in text_of(smtp_outbox[0])
    assert ("wrong account" in text_of(smtp_outbox[0])) is ("subaccount" in over)


async def test_webhook_amount_is_not_trusted_over_verify(app_client, db, open_checkout, paystack):
    _, invoice_id, _ = await open_checkout()
    data = {**paystack.succeed(amount=100), "amount": 5000000}
    await send_webhook(app_client, data)
    assert (await stored(db, invoice_id))["status"] == "sent"


@pytest.mark.parametrize("reference", ["INVPAY-unknown", "otherservice_123", None, 42])
async def test_unknown_reference_is_ignored(app_client, db, vendor, make_invoice, paystack, smtp_outbox, reference):
    user = await vendor()
    invoice_id = await make_invoice(user)
    resp = await send_webhook(app_client, {
        "id": 1, "reference": reference, "status": "success", "amount": 5000000, "currency": "NGN", "customer": {"email": user.email},
    })
    assert resp.status_code == 200 and paystack.verify_calls == 0
    assert (await stored(db, invoice_id))["status"] == "sent" and not smtp_outbox
    assert await db.paystack_events_failed.count_documents({}) == 0
    assert (await db.users.find_one({"_id": ObjectId(user.id)})).get("is_pro") is not True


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
    _, invoice_id, token = await open_checkout()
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
