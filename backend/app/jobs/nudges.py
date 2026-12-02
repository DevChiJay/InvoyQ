"""Growth message job: welcome, first-invoice nudges, and the one-off Nudge 2 backfill.

Run every 15 minutes from cron:

    python -m app.jobs.nudges                     # regular schedule
    python -m app.jobs.nudges --dry-run           # print what is due, claim/send nothing
    python -m app.jobs.nudges --backfill-nudge2   # once, on ship day

Nothing is sent unless GROWTH_EMAILS_ENABLED is true; push also needs PUSH_ENABLED.

Send flow per user: due_message() -> re-count invoices -> claim() in message_log (unique per
user + message, so overlapping runs send once) -> email unless opted out -> push if the user has
tokens and allows push -> mark(). A message with no usable channel is marked "skipped"; an SMTP
failure is marked "failed". Either way it is never retried: never double-sending beats always-sending.
"""

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import settings
from app.db.indexes_spec import MONGO_INDEXES
from app.repositories.message_log_repository import MessageLogRepository
from app.repositories.push_token_repository import PushTokenRepository
from app.services.email import email_service
from app.services.growth.messages import EmailContent, first_name, push_content, render_email
from app.services.growth.schedule import STOP_AFTER, MessageKey, UserFacts, due_message, parse_window
from app.services.growth.unsubscribe import unsubscribe_url
from app.services.push import send_push
from app.utils.logger import get_logger

logger = get_logger(__name__)

EmailSender = Callable[[str, EmailContent, str], Awaitable[None]]
PushSender = Callable[[list[str], str, str, dict], Awaitable[list[str]]]

BACKFILL_SINCE = timedelta(days=14)
_USER_FIELDS = {
    "email": 1,
    "full_name": 1,
    "is_verified": 1,
    "verified_at": 1,
    "growth_email_opt_out": 1,
    "push_opt_out": 1,
}


async def send_email(to_email: str, content: EmailContent, unsubscribe: str) -> None:
    """Default email sender: SMTP (blocking) in a worker thread."""
    await asyncio.to_thread(email_service.send_growth_email, to_email, content, unsubscribe)


async def _invoice_count(db: AsyncIOMotorDatabase, user_id: str) -> int:
    # Every invoice counts, soft-deleted ones included. We only need to know "any or none".
    return await db.invoices.count_documents({"user_id": user_id}, limit=1)


async def _user_facts(db: AsyncIOMotorDatabase, user_doc: dict, now: datetime) -> UserFacts:
    user_id = str(user_doc["_id"])
    return UserFacts(
        verified_at=user_doc.get("verified_at"),
        is_verified=bool(user_doc.get("is_verified")),
        invoice_count=await _invoice_count(db, user_id),
        email_opt_out=bool(user_doc.get("growth_email_opt_out")),
        sent=await MessageLogRepository(db).sent_times(user_id),
    )


async def _deliver(
    db: AsyncIOMotorDatabase,
    user_doc: dict,
    message: MessageKey,
    now: datetime,
    email_sender: EmailSender,
    push_sender: PushSender,
    also_skip: tuple[MessageKey, ...] = (),
) -> bool:
    """Claim and send one message. Returns True if this call claimed it (whatever the outcome)."""
    user_id = str(user_doc["_id"])
    if await _invoice_count(db, user_id) > 0:
        return False  # an invoice appeared since the facts were read
    log = MessageLogRepository(db)
    if not await log.claim(user_id, message, now):
        return False  # another run (or the verify request) got there first
    for other in also_skip:
        await log.insert_skipped(user_id, other, now)

    channels: list[str] = []
    failed = False

    if user_doc.get("is_verified") and user_doc.get("email") and not user_doc.get("growth_email_opt_out"):
        link = unsubscribe_url(user_id)
        content = render_email(message, first_name(user_doc.get("full_name")), link)
        try:
            await email_sender(user_doc["email"], content, link)
            channels.append("email")
        except Exception as exc:
            failed = True
            logger.warning("Growth email %s for user %s failed: %s", message, user_id, type(exc).__name__)

    push = push_content(message)
    if push and settings.PUSH_ENABLED and not user_doc.get("push_opt_out"):
        tokens_repo = PushTokenRepository(db)
        tokens = await tokens_repo.tokens_for_user(user_id)
        if tokens:
            try:
                dead = await push_sender(tokens, push.title, push.body, push.data)
                await tokens_repo.delete_tokens(dead)
                if len(set(dead)) < len(tokens):
                    channels.append("push")
            except Exception as exc:
                failed = True
                logger.warning("Growth push %s for user %s failed: %s", message, user_id, type(exc).__name__)

    status = "sent" if channels else ("failed" if failed else "skipped")
    await log.mark(user_id, message, status, channels)
    return True


async def run_once(
    db: AsyncIOMotorDatabase,
    now: datetime,
    *,
    email_sender: EmailSender | None = None,
    push_sender: PushSender | None = None,
    dry_run: bool = False,
) -> dict[MessageKey, int]:
    """One pass of the regular schedule. Returns {message: users claimed} (or due, for a dry run)."""
    counts: Counter = Counter()
    if not dry_run and not settings.GROWTH_EMAILS_ENABLED:
        return {}
    window = parse_window(settings.GROWTH_SEND_WINDOW)
    cursor = db.users.find(
        {
            "is_verified": True,
            "is_active": {"$ne": False},
            "verified_at": {"$gte": now - STOP_AFTER, "$lte": now},
        },
        _USER_FIELDS,
    )
    async for user_doc in cursor:
        facts = await _user_facts(db, user_doc, now)
        message = due_message(facts, now, settings.GROWTH_SHIP_DATE, window)
        if message is None:
            continue
        if dry_run or await _deliver(
            db, user_doc, message, now, email_sender or send_email, push_sender or send_push
        ):
            counts[message] += 1
    return dict(counts)


async def send_welcome_now(
    db: AsyncIOMotorDatabase,
    user_id: str,
    now: datetime | None = None,
    email_sender: EmailSender | None = None,
) -> bool:
    """Send the welcome right after verification (any hour). True if this call claimed it.

    Uses the same claim as the job, so the two can't both send it; if this fails before claiming,
    the job sends it later inside the send window.
    """
    if not settings.GROWTH_EMAILS_ENABLED:
        return False
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    user_doc = await db.users.find_one({"_id": ObjectId(user_id)}, _USER_FIELDS)
    if not user_doc:
        return False
    facts = await _user_facts(db, user_doc, now)
    if due_message(facts, now, settings.GROWTH_SHIP_DATE, window=(0, 24)) != "welcome":
        return False
    return await _deliver(db, user_doc, "welcome", now, email_sender or send_email, send_push)


async def run_backfill(
    db: AsyncIOMotorDatabase,
    now: datetime,
    *,
    email_sender: EmailSender | None = None,
    push_sender: PushSender | None = None,
    dry_run: bool = False,
) -> int:
    """One-off Nudge 2 for users verified (or, for old rows, created) in the last 14 days with no
    invoices and no growth messages yet. Also records welcome/nudge1/nudge2 as skipped for them so
    the regular schedule sends nothing else. Safe to run twice. Returns users claimed (or due)."""
    if not dry_run and not settings.GROWTH_EMAILS_ENABLED:
        return 0
    since = now - BACKFILL_SINCE
    cursor = db.users.find(
        {
            "is_verified": True,
            "is_active": {"$ne": False},
            "growth_email_opt_out": {"$ne": True},
            "$or": [
                {"verified_at": {"$gte": since, "$lte": now}},
                {"verified_at": None, "created_at": {"$gte": since, "$lte": now}},
            ],
        },
        _USER_FIELDS,
    )
    log = MessageLogRepository(db)
    count = 0
    async for user_doc in cursor:
        user_id = str(user_doc["_id"])
        if await _invoice_count(db, user_id) > 0:
            continue
        if await log.sent_times(user_id):
            continue  # already in the regular flow (or already backfilled)
        if dry_run or await _deliver(
            db,
            user_doc,
            "nudge2_backfill",
            now,
            email_sender or send_email,
            push_sender or send_push,
            also_skip=("welcome", "nudge1", "nudge2"),
        ):
            count += 1
    return count


async def _ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """The unique message_log index is what makes overlapping runs safe; don't rely on the API having started."""
    for name in ("message_log", "push_tokens"):
        for spec in MONGO_INDEXES[name]:
            options = {k: v for k, v in spec.items() if k != "keys"}
            await db[name].create_index(spec["keys"], **options)


async def _main(backfill: bool, dry_run: bool) -> None:
    client = AsyncIOMotorClient(settings.MONGODB_URI, serverSelectionTimeoutMS=5000)
    db = client[settings.MONGODB_DB_NAME]
    started = datetime.now(timezone.utc).replace(tzinfo=None)
    prefix = f"{started.isoformat(timespec='seconds')}Z nudges"
    try:
        if not dry_run and not settings.GROWTH_EMAILS_ENABLED:
            print(f"{prefix}: GROWTH_EMAILS_ENABLED is false, nothing sent")
            return
        if not dry_run:
            await _ensure_indexes(db)
        mode = " (dry run, nothing claimed or sent)" if dry_run else ""
        if backfill:
            n = await run_backfill(db, started, dry_run=dry_run)
            print(f"{prefix} backfill{mode}: nudge2_backfill={n}")
        else:
            counts = await run_once(db, started, dry_run=dry_run)
            summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "nothing due"
            print(f"{prefix}{mode}: {summary}")
    finally:
        client.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.jobs.nudges", description=__doc__.split("\n")[0])
    parser.add_argument("--backfill-nudge2", action="store_true", help="one-off Nudge 2 backfill (ship day)")
    parser.add_argument("--dry-run", action="store_true", help="print counts only; claim and send nothing")
    args = parser.parse_args(argv)
    asyncio.run(_main(args.backfill_nudge2, args.dry_run))


if __name__ == "__main__":
    main()
