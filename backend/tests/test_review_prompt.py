"""In-app review prompt rule: ask after the 3rd invoice created in the app, then at most once every 90 days."""

from datetime import datetime, timedelta

from bson import ObjectId

from app.services.growth.review import should_request_review

NOW = datetime(2026, 12, 3, 12, 0, 0)


async def stored(db, user_id) -> dict:
    return await db.users.find_one({"_id": ObjectId(user_id)})


# --- pure rule ---


def test_first_launch_user_with_no_invoices_is_not_asked():
    assert should_request_review(0, None, NOW) is False


def test_first_and_second_invoice_are_not_asked():
    assert should_request_review(1, None, NOW) is False
    assert should_request_review(2, None, NOW) is False


def test_third_invoice_is_asked():
    assert should_request_review(3, None, NOW) is True


def test_fourth_invoice_right_after_a_prompt_is_not_asked():
    assert should_request_review(4, NOW, NOW) is False


def test_89_days_after_a_prompt_is_not_asked_90_days_is():
    assert should_request_review(10, NOW - timedelta(days=89), NOW) is False
    assert should_request_review(10, NOW - timedelta(days=90), NOW) is True


# --- endpoints ---


async def test_endpoints_require_auth(app_client):
    assert (await app_client.post("/v1/me/invoice-saved")).status_code in (401, 403)
    assert (await app_client.post("/v1/me/review-prompt")).status_code in (401, 403)


async def test_first_and_second_invoice_say_no_third_says_yes(db, app_client, make_user, as_user):
    user = as_user(await make_user())
    for _ in range(2):
        r = await app_client.post("/v1/me/invoice-saved")
        assert r.status_code == 200
        assert r.json() == {"request_review": False}
    r = await app_client.post("/v1/me/invoice-saved")
    assert r.json() == {"request_review": True}
    assert (await stored(db, user.id))["invoice_saved_count"] == 3


async def test_recording_the_prompt_stops_the_next_invoice(db, app_client, make_user, as_user):
    user = as_user(await make_user(invoice_saved_count=2))
    assert (await app_client.post("/v1/me/invoice-saved")).json() == {"request_review": True}

    r = await app_client.post("/v1/me/review-prompt")
    assert r.status_code == 204
    assert (await stored(db, user.id))["review_prompt_requested_at"] is not None

    assert (await app_client.post("/v1/me/invoice-saved")).json() == {"request_review": False}


async def test_asking_again_after_90_days_not_after_89(db, app_client, make_user, as_user):
    now = datetime.utcnow()
    user = as_user(
        await make_user(invoice_saved_count=5, review_prompt_requested_at=now - timedelta(days=89, hours=23))
    )
    assert (await app_client.post("/v1/me/invoice-saved")).json() == {"request_review": False}

    await db.users.update_one(
        {"_id": ObjectId(user.id)},
        {"$set": {"review_prompt_requested_at": now - timedelta(days=90, minutes=1)}},
    )
    assert (await app_client.post("/v1/me/invoice-saved")).json() == {"request_review": True}


async def test_saved_count_is_atomic_under_concurrency(db, app_client, make_user, as_user):
    import asyncio

    user = as_user(await make_user())
    await asyncio.gather(*[app_client.post("/v1/me/invoice-saved") for _ in range(5)])
    assert (await stored(db, user.id))["invoice_saved_count"] == 5
