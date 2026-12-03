"""Free-plan limit message and GET /v1/usage: app-store safe for iOS/Android, unchanged for web."""

import re
from datetime import datetime, timedelta

import pytest

from app.core.config import settings
from app.db.mongo import mongodb
from app.repositories.client_repository import ClientRepository
from app.schemas.client import ClientCreate
from app.services.plans import EXTRACTIONS, INVOICES, UsageService, limit_reached_error, period_for

PLATFORM = "X-Client-Platform"
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
FORBIDDEN = re.compile(r"upgrade|pro\b|₦|\$|price|checkout|invoyq\.com|subscribe|web", re.IGNORECASE)
APP_PLATFORMS = ["ios", "android", "mobile"]


async def _at_limit(db, user, resource):
    """Put this month's usage document at the Free limit so the next call is refused."""
    limit = {INVOICES: settings.FREE_INVOICES_PER_MONTH, EXTRACTIONS: settings.FREE_EXTRACTIONS_PER_MONTH}[resource]
    await db.usage.update_one(
        {"user_id": str(user.id), "period": period_for()},
        {"$set": {"user_id": str(user.id), "period": period_for(), INVOICES: 0, EXTRACTIONS: 0, resource: limit}},
        upsert=True,
    )
    return limit


async def _invoice_body(db, user):
    client = await ClientRepository(db).create_client(str(user.id), ClientCreate(name="Acme"))
    return {
        "client_id": str(client.id),
        "items": [{"description": "Work", "quantity": "1", "unit_price": "10"}],
        "subtotal": "10",
        "tax": "0",
        "total": "10",
    }


def _pro_user_fields():
    return {"is_pro": True, "subscription_end_date": datetime.utcnow() + timedelta(days=10)}


# --- limit_reached_error (unit) ---------------------------------------------------------------


@pytest.mark.parametrize("resource", [INVOICES, EXTRACTIONS])
@pytest.mark.parametrize("platform", APP_PLATFORMS)
def test_app_message_has_no_upsell(resource, platform):
    err = limit_reached_error(resource, 10, 10, datetime(2026, 12, 5), platform=platform)
    detail = err.detail
    assert err.status_code == 403
    assert not FORBIDDEN.search(detail["message"]), detail["message"]
    assert detail["message"].endswith("They reset on 1 Jan.") or detail["message"].endswith("It resets on 1 Jan.")
    assert set(detail) == {"code", "resource", "limit", "used", "resets_at", "message"}


def test_extraction_app_message_exact():
    err = limit_reached_error(EXTRACTIONS, 10, 10, datetime(2026, 12, 5), platform="ios")
    assert err.detail["message"] == "You've used all 10 AI extractions on the Free plan this month. They reset on 1 Jan."


@pytest.mark.parametrize("resource", [INVOICES, EXTRACTIONS])
def test_web_message_keeps_upgrade(resource):
    default = limit_reached_error(resource, 10, 10, datetime(2026, 12, 5))
    web = limit_reached_error(resource, 10, 10, datetime(2026, 12, 5), platform="web")
    assert default.detail == web.detail
    assert "Upgrade to Pro" in web.detail["message"]


# --- HTTP ------------------------------------------------------------------------------------


@pytest.mark.parametrize("platform", ["ios", "android"])
async def test_invoice_403_for_apps_has_no_upsell(app_client, db, make_user, as_user, platform):
    user = as_user(await make_user())
    body = await _invoice_body(db, user)
    limit = await _at_limit(db, user, INVOICES)

    res = await app_client.post("/v1/invoices", json=body, headers={PLATFORM: platform})

    assert res.status_code == 403
    detail = res.json()["detail"]
    assert detail["code"] == "limit_reached" and detail["resource"] == INVOICES and detail["limit"] == limit
    assert not FORBIDDEN.search(detail["message"]), detail["message"]


async def test_invoice_403_for_web_keeps_upgrade(app_client, db, make_user, as_user):
    user = as_user(await make_user())
    body = await _invoice_body(db, user)
    await _at_limit(db, user, INVOICES)

    for headers in (BROWSER, {**BROWSER, PLATFORM: "web"}, {PLATFORM: "web"}):
        res = await app_client.post("/v1/invoices", json=body, headers=headers)
        assert res.status_code == 403
        assert "Upgrade to Pro" in res.json()["detail"]["message"]


@pytest.mark.parametrize("platform", ["ios", "android"])
async def test_extraction_403_for_apps_has_no_upsell(app_client, db, make_user, as_user, platform):
    user = as_user(await make_user())
    limit = await _at_limit(db, user, EXTRACTIONS)

    res = await app_client.post("/v1/extract-job-details", data={"text": "Logo for Tunde, 50k"}, headers={PLATFORM: platform})

    assert res.status_code == 403
    detail = res.json()["detail"]
    assert detail["code"] == "limit_reached" and detail["resource"] == EXTRACTIONS and detail["limit"] == limit
    assert not FORBIDDEN.search(detail["message"]), detail["message"]


async def test_extraction_403_for_web_keeps_upgrade(app_client, db, make_user, as_user):
    user = as_user(await make_user())
    await _at_limit(db, user, EXTRACTIONS)

    res = await app_client.post("/v1/extract-job-details", data={"text": "Logo for Tunde, 50k"}, headers=BROWSER)

    assert res.status_code == 403
    assert "Upgrade to Pro" in res.json()["detail"]["message"]


# --- Pro is not capped -----------------------------------------------------------------------


async def test_pro_user_not_capped(db, make_user):
    user = await make_user(**_pro_user_fields())
    await db.usage.insert_one(
        {
            "user_id": str(user.id),
            "period": period_for(),
            INVOICES: settings.FREE_INVOICES_PER_MONTH,
            EXTRACTIONS: settings.FREE_EXTRACTIONS_PER_MONTH,
        }
    )

    service = UsageService(db)
    await service.consume(user, INVOICES, platform="ios")
    await service.consume(user, EXTRACTIONS, platform="ios")

    doc = await db.usage.find_one({"user_id": str(user.id), "period": period_for()})
    assert doc[INVOICES] == settings.FREE_INVOICES_PER_MONTH + 1
    assert doc[EXTRACTIONS] == settings.FREE_EXTRACTIONS_PER_MONTH + 1


async def test_pro_user_creates_invoice_past_free_limit(app_client, db, make_user, as_user, monkeypatch):
    monkeypatch.setattr(mongodb, "client", db.client)  # the invoice route opens its transaction on the global client
    user = as_user(await make_user(**_pro_user_fields()))
    body = await _invoice_body(db, user)
    await _at_limit(db, user, INVOICES)

    res = await app_client.post("/v1/invoices", json=body, headers={PLATFORM: "ios"})

    assert res.status_code == 201, res.text


async def test_lapsed_pro_is_capped_with_platform_message(db, make_user):
    user = await make_user(is_pro=True, subscription_end_date=datetime.utcnow() - timedelta(days=1))
    await _at_limit(db, user, EXTRACTIONS)

    with pytest.raises(Exception) as exc:
        await UsageService(db).consume(user, EXTRACTIONS, platform="android")

    assert exc.value.status_code == 403
    assert not FORBIDDEN.search(exc.value.detail["message"])


def test_pro_cap_message_is_not_a_free_plan_upsell():
    err = limit_reached_error(EXTRACTIONS, 100, 100, datetime(2026, 12, 5), platform="web", pro=True)
    message = err.detail["message"]
    assert message == "You've used all 100 AI extractions this month. They reset on 1 Jan."
    assert "Free plan" not in message and "Upgrade" not in message


async def test_pro_user_at_pro_cap_gets_no_free_plan_message(db, make_user, monkeypatch):
    monkeypatch.setattr(settings, "PRO_EXTRACTIONS_PER_MONTH", 5)
    user = await make_user(**_pro_user_fields())
    await db.usage.insert_one({"user_id": str(user.id), "period": period_for(), INVOICES: 0, EXTRACTIONS: 5})

    with pytest.raises(Exception) as exc:
        await UsageService(db).consume(user, EXTRACTIONS)

    assert exc.value.status_code == 403
    message = exc.value.detail["message"]
    assert exc.value.detail["limit"] == 5
    assert "Free plan" not in message and "Upgrade" not in message


async def test_usage_web_reports_pro_extractions_limit(app_client, make_user, as_user, monkeypatch):
    as_user(await make_user())
    monkeypatch.setattr(settings, "PRO_EXTRACTIONS_PER_MONTH", None)
    assert (await app_client.get("/v1/usage", headers=BROWSER)).json()["pro_extractions_limit"] is None
    monkeypatch.setattr(settings, "PRO_EXTRACTIONS_PER_MONTH", 100)
    assert (await app_client.get("/v1/usage", headers=BROWSER)).json()["pro_extractions_limit"] == 100


@pytest.mark.parametrize("platform", ["ios", "android"])
async def test_usage_for_apps_has_no_pro_extractions_limit(app_client, make_user, as_user, platform):
    as_user(await make_user())
    res = await app_client.get("/v1/usage", headers={PLATFORM: platform})
    assert "pro_extractions_limit" not in res.json()


# --- GET /v1/usage ---------------------------------------------------------------------------


@pytest.mark.parametrize("platform", ["ios", "android"])
async def test_usage_for_apps_has_no_payments_enabled(app_client, make_user, as_user, platform):
    as_user(await make_user())

    res = await app_client.get("/v1/usage", headers={PLATFORM: platform})

    assert res.status_code == 200
    body = res.json()
    assert "payments_enabled" not in body
    assert not any(re.search(r"price|amount|kobo|checkout|currency", key, re.IGNORECASE) for key in body)
    assert body["plan"] == "free"
    assert body[INVOICES]["limit"] == settings.FREE_INVOICES_PER_MONTH


@pytest.mark.parametrize("headers", [BROWSER, {**BROWSER, PLATFORM: "web"}, {PLATFORM: "web"}])
async def test_usage_for_web_has_payments_enabled(app_client, make_user, as_user, headers):
    as_user(await make_user())

    res = await app_client.get("/v1/usage", headers=headers)

    assert res.status_code == 200
    assert res.json()["payments_enabled"] == settings.PAYMENTS_ENABLED


# --- Old app builds: no X-Client-Platform header, told apart by user agent --------------------

OLD_APP_HEADERS = [
    pytest.param({"User-Agent": "okhttp/4.9.2"}, id="okhttp"),
    pytest.param({"User-Agent": "InvoyQ/1 CFNetwork/1490 Darwin/23.0.0"}, id="cfnetwork"),
    pytest.param({PLATFORM: "mobile"}, id="mobile-header"),
    pytest.param({PLATFORM: "mobile", **BROWSER}, id="mobile-header-with-mozilla"),
]


@pytest.mark.parametrize("headers", OLD_APP_HEADERS)
async def test_old_app_builds_get_app_invoice_message(app_client, db, make_user, as_user, headers):
    user = as_user(await make_user())
    body = await _invoice_body(db, user)
    await _at_limit(db, user, INVOICES)

    res = await app_client.post("/v1/invoices", json=body, headers=headers)

    assert res.status_code == 403
    assert not FORBIDDEN.search(res.json()["detail"]["message"])


@pytest.mark.parametrize("headers", OLD_APP_HEADERS)
async def test_old_app_builds_get_app_extraction_message(app_client, db, make_user, as_user, headers):
    user = as_user(await make_user())
    await _at_limit(db, user, EXTRACTIONS)

    res = await app_client.post("/v1/extract-job-details", data={"text": "Logo for Tunde, 50k"}, headers=headers)

    assert res.status_code == 403
    assert not FORBIDDEN.search(res.json()["detail"]["message"])


@pytest.mark.parametrize("headers", OLD_APP_HEADERS)
async def test_old_app_builds_get_usage_without_payments_enabled(app_client, make_user, as_user, headers):
    as_user(await make_user())

    res = await app_client.get("/v1/usage", headers=headers)

    assert res.status_code == 200
    assert "payments_enabled" not in res.json()


async def test_headerless_browser_is_web(app_client, db, make_user, as_user):
    user = as_user(await make_user())
    body = await _invoice_body(db, user)
    await _at_limit(db, user, INVOICES)

    res = await app_client.post("/v1/invoices", json=body, headers=BROWSER)
    assert "Upgrade to Pro" in res.json()["detail"]["message"]

    res = await app_client.get("/v1/usage", headers=BROWSER)
    assert "payments_enabled" in res.json()


def test_client_platform_for_limits():
    from app.utils.platform import client_platform_for_limits as f

    assert f("ios", "Mozilla/5.0") == "ios"
    assert f("android", None) == "android"
    assert f("mobile", "Mozilla/5.0") == "mobile"
    assert f(None, "okhttp/4.9.2") == "mobile"
    assert f(None, None) == "mobile"
    assert f(None, "Mozilla/5.0 Chrome") == "web"
    assert f("web", "okhttp/4.9.2") == "web"
