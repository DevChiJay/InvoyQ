"""Expo push tokens, one row per token (a device). A token belongs to whoever registered it last."""

from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError


class PushTokenRepository:
    def __init__(self, db: AsyncIOMotorDatabase):
        self.collection = db["push_tokens"]

    async def upsert(self, user_id: str, token: str, platform: str, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc).replace(tzinfo=None)
        update = {
            "$set": {"user_id": user_id, "platform": platform, "last_seen_at": now},
            "$setOnInsert": {"created_at": now},
        }
        try:
            await self.collection.update_one({"token": token}, update, upsert=True)
        except DuplicateKeyError:  # a concurrent upsert inserted it first; now it's a plain update
            await self.collection.update_one({"token": token}, update)

    async def tokens_for_user(self, user_id: str) -> list[str]:
        cursor = self.collection.find({"user_id": user_id}, {"token": 1}).sort("created_at", 1)
        return [row["token"] async for row in cursor]

    async def delete_for_user(self, user_id: str, token: str) -> bool:
        result = await self.collection.delete_one({"user_id": user_id, "token": token})
        return result.deleted_count > 0

    async def delete_tokens(self, tokens: list[str]) -> int:
        if not tokens:
            return 0
        result = await self.collection.delete_many({"token": {"$in": tokens}})
        return result.deleted_count
