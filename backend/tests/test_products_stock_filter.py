"""GET /v1/products?stock_status=in|low|out: out = 0, low = 1-10, in = more than 10."""

from datetime import datetime

import pytest


async def seed(db, user_id: str) -> None:
    now = datetime.utcnow()
    docs = [
        {"name": name, "sku": f"PROD-{i}", "unit_price": "100", "quantity_available": q,
         "is_active": True, "user_id": user_id, "created_at": now, "updated_at": now}
        for i, (name, q) in enumerate(
            [("Empty", 0), ("One left", 1), ("Ten left", 10), ("Eleven", 11), ("Plenty", 200)], start=1
        )
    ]
    await db.products.insert_many(docs)


async def names(app_client, **params) -> list[str]:
    r = await app_client.get("/v1/products", params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == len(body["items"])
    return sorted(p["name"] for p in body["items"])


@pytest.mark.parametrize(
    "status, expected",
    [
        ("out", ["Empty"]),
        ("low", ["One left", "Ten left"]),
        ("in", ["Eleven", "Plenty"]),
    ],
)
async def test_stock_bands(db, app_client, make_user, as_user, status, expected):
    user = as_user(await make_user())
    await seed(db, str(user.id))
    assert await names(app_client, stock_status=status) == expected


async def test_no_filter_lists_everything(db, app_client, make_user, as_user):
    user = as_user(await make_user())
    await seed(db, str(user.id))
    assert len(await names(app_client)) == 5


async def test_unknown_band_is_rejected(app_client, make_user, as_user):
    as_user(await make_user())
    r = await app_client.get("/v1/products", params={"stock_status": "some"})
    assert r.status_code == 422
