"""Log of growth messages (welcome, nudges): one row per (user, message), enforced by a unique index.

A row is created by `claim()` *before* anything is sent, so two overlapping job runs (or the job
racing the verify-email request) can never both send the same message: the second insert fails.
Every row counts as "the message" whatever its status, so nothing is ever re-sent.
"""

from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

MessageStatus = str  # "sending" | "sent" | "skipped" | "failed"


class MessageLogRepository:
    def __init__(self, db: AsyncIOMotorDatabase):
        self.collection = db["message_log"]

    async def _insert(self, user_id: str, message: str, status: str, now: datetime | None) -> bool:
        try:
            await self.collection.insert_one(
                {
                    "user_id": user_id,
                    "message": message,
                    "channels": [],
                    "status": status,
                    "created_at": now or datetime.now(timezone.utc).replace(tzinfo=None),
                }
            )
            return True
        except DuplicateKeyError:
            return False

    async def claim(self, user_id: str, message: str, now: datetime | None = None) -> bool:
        """Reserve the right to send `message` to this user. False if it was already claimed."""
        return await self._insert(user_id, message, "sending", now)

    async def insert_skipped(self, user_id: str, message: str, now: datetime | None = None) -> bool:
        """Record `message` as never to be sent (used by the backfill). False if a row already exists."""
        return await self._insert(user_id, message, "skipped", now)

    async def mark(self, user_id: str, message: str, status: MessageStatus, channels: list[str]) -> None:
        await self.collection.update_one(
            {"user_id": user_id, "message": message},
            {"$set": {"status": status, "channels": channels, "updated_at": datetime.now(timezone.utc).replace(tzinfo=None)}},
        )

    async def sent_times(self, user_id: str) -> dict[str, datetime]:
        """{message: created_at} for every row of this user, whatever its status."""
        cursor = self.collection.find({"user_id": user_id}, {"message": 1, "created_at": 1})
        return {row["message"]: row["created_at"] async for row in cursor}

    async def user_ids_with_rows(self, user_ids: list[str]) -> set[str]:
        return set(await self.collection.distinct("user_id", {"user_id": {"$in": user_ids}}))
