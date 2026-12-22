"""PaystackClient against httpx.MockTransport: request shapes, return values, no secrets in errors."""

import json

import httpx
import pytest

from app.services.paystack import PaystackClient, PaystackError

SECRET = "sk_test_secretvalue123"


def make_client(handler):
    return PaystackClient(SECRET, "https://api.paystack.test", transport=httpx.MockTransport(handler))


async def test_initialize_sends_plan_and_amount():
    seen = {}

    def handler(request: httpx.Request):
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"status": True, "data": {
            "authorization_url": "https://checkout.paystack.com/abc", "reference": "ref_1", "access_code": "x"}})

    client = make_client(handler)
    result = await client.initialize("a@example.com", "PLN_1", "ref_1", "https://app/cb", {"user_id": "u1"})
    assert result == {"authorization_url": "https://checkout.paystack.com/abc", "reference": "ref_1"}
    assert seen["method"] == "POST" and seen["path"] == "/transaction/initialize"
    assert seen["auth"] == f"Bearer {SECRET}"
    assert seen["body"]["plan"] == "PLN_1"
    assert seen["body"]["amount"] == 1500000
    assert seen["body"]["email"] == "a@example.com"
    assert seen["body"]["callback_url"] == "https://app/cb"
    assert seen["body"]["metadata"] == {"user_id": "u1"}


async def test_verify_fetch_manage_disable_create_plan():
    def handler(request: httpx.Request):
        path = request.url.path
        if path == "/transaction/verify/ref_1":
            return httpx.Response(200, json={"status": True, "data": {"status": "success", "amount": 1500000}})
        if path == "/subscription/SUB_1":
            return httpx.Response(200, json={"status": True, "data": {"subscription_code": "SUB_1"}})
        if path == "/subscription/SUB_1/manage/link":
            return httpx.Response(200, json={"status": True, "data": {"link": "https://paystack.com/manage/x"}})
        if path == "/subscription/disable":
            assert json.loads(request.content) == {"code": "SUB_1", "token": "tok"}
            return httpx.Response(200, json={"status": True, "message": "Subscription disabled successfully"})
        if path == "/plan":
            assert json.loads(request.content) == {
                "name": "InvoyQ Pro (NGN)", "amount": 1500000, "interval": "monthly", "currency": "NGN"}
            return httpx.Response(200, json={"status": True, "data": {"plan_code": "PLN_new"}})
        return httpx.Response(404, json={"status": False, "message": "nope"})

    client = make_client(handler)
    assert (await client.verify("ref_1"))["status"] == "success"
    assert (await client.fetch_subscription("SUB_1"))["subscription_code"] == "SUB_1"
    assert await client.manage_link("SUB_1") == "https://paystack.com/manage/x"
    await client.disable_subscription("SUB_1", "tok")
    assert await client.create_plan("InvoyQ Pro (NGN)", 1500000, "monthly", "NGN") == "PLN_new"


async def test_errors_do_not_leak_secret():
    def handler(request):
        return httpx.Response(401, json={"status": False, "message": "Invalid key"})

    client = make_client(handler)
    with pytest.raises(PaystackError) as exc:
        await client.verify("ref_1")
    assert SECRET not in str(exc.value)
    assert "Invalid key" in str(exc.value)
    assert exc.value.status_code == 401


async def test_status_false_is_an_error():
    def handler(request):
        return httpx.Response(200, json={"status": False, "message": "Plan not found"})

    with pytest.raises(PaystackError):
        await make_client(handler).fetch_subscription("SUB_x")


async def test_network_error_wrapped_without_secret():
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(PaystackError) as exc:
        await make_client(handler).verify("ref_1")
    assert SECRET not in str(exc.value)


def test_repr_hides_secret():
    client = PaystackClient(SECRET, "https://api.paystack.test")
    assert SECRET not in repr(client)


# --- plan script -------------------------------------------------------------

from app.core.config import settings  # noqa: E402
from scripts import create_paystack_plan as plan_script  # noqa: E402


async def test_plan_script_dry_run_prints_body_not_key(monkeypatch, capsys):
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", SECRET)
    called = []
    monkeypatch.setattr(plan_script.PaystackClient, "create_plan", lambda *a, **k: called.append(1))
    assert await plan_script.main(["--name", "InvoyQ Pro (NGN)"]) == 0
    out = capsys.readouterr().out
    assert '"amount": 1500000' in out and '"interval": "monthly"' in out and '"currency": "NGN"' in out
    assert SECRET not in out
    assert called == []


async def test_plan_script_refuses_live_key_without_flag(monkeypatch, capsys):
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", "sk_live_realkey")
    assert await plan_script.main(["--apply"]) == 2
    captured = capsys.readouterr()
    assert "sk_live_realkey" not in captured.out + captured.err


async def test_plan_script_apply_prints_only_plan_code(monkeypatch, capsys):
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", SECRET)

    async def fake_create_plan(self, name, amount, interval, currency):
        assert (amount, interval, currency) == (1500000, "monthly", "NGN")
        return "PLN_abc123"

    monkeypatch.setattr(plan_script.PaystackClient, "create_plan", fake_create_plan)
    assert await plan_script.main(["--apply"]) == 0
    assert capsys.readouterr().out == "PLN_abc123\n"


async def test_invoice_payment_always_names_the_split():
    bodies = []

    def handler(request: httpx.Request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"status": True, "data": {"authorization_url": "https://c.test/1"}})

    client = make_client(handler)
    args = dict(email="a@example.com", amount=5000000, reference="INVPAY-1", callback_url="https://app/pay/t")
    await client.initialize_invoice_payment(**args, subaccount="ACCT_1", transaction_charge=50000)
    await client.initialize_invoice_payment(**args, subaccount="ACCT_1", transaction_charge=0)
    with pytest.raises(PaystackError):  # never falls back to the main account
        await client.initialize_invoice_payment(**args, subaccount="", transaction_charge=0)
    assert [b["transaction_charge"] for b in bodies] == [50000, 0]
    assert all(b["subaccount"] == "ACCT_1" and b["bearer"] == "subaccount" and "plan" not in b for b in bodies)


async def test_banks_accounts_and_subaccounts():
    def handler(request: httpx.Request):
        path, method = request.url.path, request.method
        if path == "/bank":
            return httpx.Response(200, json={"status": True, "data": [
                {"name": "Zenith Bank", "code": "057"}, {"name": "Access Bank", "code": "044"},
                {"name": "Closed", "code": "999", "active": False}]})
        if path == "/bank/resolve":
            assert dict(request.url.params) == {"account_number": "0000000000", "bank_code": "057"}
            return httpx.Response(200, json={"status": True, "data": {"account_name": " ADA NWOSU "}})
        if path == "/subaccount" and method == "POST":
            return httpx.Response(200, json={"status": True, "data": {"subaccount_code": "ACCT_1"}})
        assert path == "/subaccount/ACCT_1" and method == "GET"
        return httpx.Response(200, json={"status": True, "data": {"subaccount_code": "ACCT_1", "account_number": "0000000000"}})

    client = make_client(handler)
    assert [b["code"] for b in await client.list_banks()] == ["044", "001", "057"]
    live = PaystackClient("sk_live_x", "https://api.paystack.test", transport=httpx.MockTransport(handler))
    assert [b["code"] for b in await live.list_banks()] == ["044", "057"]  # the test bank is never offered live
    assert await client.resolve_account("0000000000", "057") == "ADA NWOSU"
    details = dict(business_name="Ada", settlement_bank="057", account_number="0000000000")
    assert await client.create_subaccount(**details) == "ACCT_1"
    assert (await client.fetch_subaccount("ACCT_1"))["account_number"] == "0000000000"


async def test_errors_do_not_leak_account_numbers(caplog):
    client = make_client(lambda request: httpx.Response(422, json={"status": False, "message": "no"}))
    with pytest.raises(PaystackError) as err:
        await client.resolve_account("0123456789", "057")
    assert "0123456789" not in str(err.value) + caplog.text
