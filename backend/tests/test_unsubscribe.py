"""One-click unsubscribe, growth email headers, and opt-out settings."""

import logging

from bson import ObjectId

from app.core.config import settings
from app.services.email import email_service
from app.services.growth.messages import render_email
from app.services.growth.unsubscribe import make_unsubscribe_token, read_unsubscribe_token


async def opted_out(db, user_id) -> bool:
    doc = await db.users.find_one({"_id": ObjectId(user_id)})
    return bool(doc.get("growth_email_opt_out"))


def test_token_round_trip_and_tamper():
    token = make_unsubscribe_token("65a1b2c3d4e5f60718293a4b")
    assert read_unsubscribe_token(token) == "65a1b2c3d4e5f60718293a4b"
    assert read_unsubscribe_token(token[:-1] + ("0" if token[-1] != "0" else "1")) is None
    assert read_unsubscribe_token("65a1b2c3d4e5f60718293a4c" + token[24:]) is None
    assert read_unsubscribe_token("garbage") is None
    assert read_unsubscribe_token("") is None


async def test_footer_link_only_opens_the_confirm_page(db, app_client, make_user):
    # Link scanners prefetch GET links, so GET must not opt out
    user = await make_user()
    token = make_unsubscribe_token(user.id)
    r = await app_client.get("/v1/growth/unsubscribe", params={"token": token})
    assert r.status_code == 303
    assert r.headers["location"] == f"{settings.FRONTEND_URL.rstrip('/')}/unsubscribe?token={token}"
    assert not await opted_out(db, user.id)


async def test_valid_token_flips_opt_out_without_auth(db, app_client, make_user):
    user = await make_user()
    r = await app_client.post("/v1/growth/unsubscribe", params={"token": make_unsubscribe_token(user.id)})
    assert r.status_code == 200
    assert await opted_out(db, user.id)
    doc = await db.users.find_one({"_id": ObjectId(user.id)})
    assert doc["growth_email_opt_out_at"] is not None


async def test_tampered_token_is_rejected(db, app_client, make_user):
    user = await make_user()
    bad = make_unsubscribe_token(user.id)[:-2] + "zz"
    assert (await app_client.post("/v1/growth/unsubscribe", params={"token": bad})).status_code == 400
    assert not await opted_out(db, user.id)


async def test_one_click_post_returns_200(db, app_client, make_user):
    user = await make_user()
    r = await app_client.post(
        "/v1/growth/unsubscribe",
        params={"token": make_unsubscribe_token(user.id)},
        content="List-Unsubscribe=One-Click",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 200
    assert await opted_out(db, user.id)


async def test_growth_email_headers(smtp_outbox, caplog):
    caplog.set_level(logging.INFO)
    url = f"{settings.APP_BASE_URL}/v1/growth/unsubscribe?token=abc"
    content = render_email("nudge1", "Ada", url)
    email_service.send_growth_email("ada@example.com", content, url)

    [msg] = smtp_outbox
    assert msg["List-Unsubscribe"] == f"<{url}>"
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert msg["From"].startswith("InvoyQ <")
    assert msg["Subject"] == "Your first invoice takes about a minute"
    assert "!" not in msg["Subject"]
    assert smtp_outbox.connections[0][1]["timeout"] == 20
    assert "Email sent successfully" in caplog.text
    assert "ada@example.com" not in caplog.text


def test_every_email_has_the_footer_and_the_button():
    url = "https://api.example/v1/growth/unsubscribe?token=t"
    for key in ("welcome", "nudge1", "nudge2", "nudge2_backfill"):
        content = render_email(key, "<Ada>", url)
        assert "!" not in content.subject
        assert "You're getting this because you signed up for InvoyQ." in content.text
        assert url in content.html and url in content.text
        assert f"{settings.FRONTEND_URL.rstrip('/')}/go/new-invoice" in content.html
        assert "<Ada>" not in content.html and "&lt;Ada&gt;" in content.html  # names are escaped


def test_nudge1_has_no_image_unless_the_url_is_set(monkeypatch):
    url = "https://api.example/v1/growth/unsubscribe?token=t"
    monkeypatch.setattr(settings, "GROWTH_NUDGE1_IMAGE_URL", "")
    assert "<img" not in render_email("nudge1", "Ada", url).html

    image = "https://invoyq.com/email/nudge1.png"
    monkeypatch.setattr(settings, "GROWTH_NUDGE1_IMAGE_URL", image)
    html = render_email("nudge1", "Ada", url).html
    assert f'<img src="{image}" alt="The Extract with AI sheet with a pasted order and the filled-in invoice"' in html
    # Only nudge 1 carries it.
    for key in ("welcome", "nudge2", "nudge2_backfill"):
        assert "<img" not in render_email(key, "Ada", url).html


async def test_transactional_mail_ignores_opt_out(db, app_client, make_user, smtp_outbox):
    await make_user(email="reset@example.com", growth_email_opt_out=True)
    await make_user(email="unverified@example.com", is_verified=False, growth_email_opt_out=True)

    r1 = await app_client.post("/v1/auth/request-password-reset", json={"email": "reset@example.com"})
    r2 = await app_client.post("/v1/auth/resend-verification", json={"email": "unverified@example.com"})
    assert r1.status_code == 200 and r2.status_code == 200

    assert sorted(m["To"] for m in smtp_outbox) == ["reset@example.com", "unverified@example.com"]
    for msg in smtp_outbox:
        assert msg["List-Unsubscribe"] is None
        assert msg["From"].startswith(f"{settings.SMTP_FROM_NAME} <")


async def test_opt_outs_are_readable_and_patchable(db, app_client, make_user, as_user):
    user = as_user(await make_user())
    me = (await app_client.get("/v1/me")).json()
    assert me["growth_email_opt_out"] is False and me["push_opt_out"] is False

    r = await app_client.patch("/v1/me", json={"growth_email_opt_out": True, "push_opt_out": True})
    assert r.status_code == 200
    assert r.json()["growth_email_opt_out"] is True and r.json()["push_opt_out"] is True
    doc = await db.users.find_one({"_id": ObjectId(user.id)})
    assert doc["growth_email_opt_out_at"] is not None

    r = await app_client.patch("/v1/me", json={"growth_email_opt_out": False})
    assert r.json()["growth_email_opt_out"] is False
    doc = await db.users.find_one({"_id": ObjectId(user.id)})
    assert doc["growth_email_opt_out_at"] is None


async def test_push_token_register_and_delete(db, app_client, make_user, as_user):
    user = as_user(await make_user())
    token = "ExponentPushToken[xyz]"
    r = await app_client.post("/v1/me/push-tokens", json={"token": token, "platform": "ios"})
    assert r.status_code in (200, 201, 204)
    # registering again only refreshes last_seen_at
    await app_client.post("/v1/me/push-tokens", json={"token": token, "platform": "ios"})
    assert await db.push_tokens.count_documents({"user_id": user.id}) == 1

    assert (await app_client.post("/v1/me/push-tokens", json={"token": token, "platform": "web"})).status_code == 422

    r = await app_client.delete(f"/v1/me/push-tokens/{token}")
    assert r.status_code in (200, 204)
    assert await db.push_tokens.count_documents({}) == 0


async def test_push_token_moves_to_the_new_owner(db, app_client, make_user, as_user):
    first = await make_user()
    second = await make_user()
    token = "ExponentPushToken[shared]"
    as_user(first)
    await app_client.post("/v1/me/push-tokens", json={"token": token, "platform": "android"})
    as_user(second)
    await app_client.post("/v1/me/push-tokens", json={"token": token, "platform": "android"})
    docs = [d async for d in db.push_tokens.find({})]
    assert [d["user_id"] for d in docs] == [second.id]
    # the old owner can't delete a token that is no longer theirs
    as_user(first)
    await app_client.delete(f"/v1/me/push-tokens/{token}")
    assert await db.push_tokens.count_documents({}) == 1
