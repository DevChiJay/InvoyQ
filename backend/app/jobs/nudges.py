"""Growth message job: welcome, first-invoice nudges, and the one-off Nudge 2 backfill.

Run every 15 minutes from cron:

    python -m app.jobs.nudges                     # regular schedule
    python -m app.jobs.nudges --dry-run           # print what is due, claim/send nothing
    python -m app.jobs.nudges --backfill-nudge2   # once, on ship day, inside the send window
    python -m app.jobs.nudges --backfill-nudge2 --force   # run outside the send window

Nothing is sent unless GROWTH_EMAILS_ENABLED is true; push also needs PUSH_ENABLED.

Send flow per user: due_message() -> re-count invoices -> claim() in message_log (unique per
user + message, so overlapping runs send once) -> email unless opted out -> push if the user has
tokens and allows push -> mark(). Push counts as delivered only if at least one Expo ticket
came back "ok". A message with no delivered channel is marked "skipped", or "failed" if a send
attempt raised or Expo returned ticket errors (other than DeviceNotRegistered). Either way it is never retried: never double-sending beats always-sending.
"""

import argparse
import asyncio
from datetime import date, datetime, time, timedelta, timezone
from typing import Awaitable, Callable

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import settings
from app.db.indexes_spec import MONGO_INDEXES
from app.repositories.message_log_repository import MessageLogRepository
from app.repositories.push_token_repository import PushTokenRepository
from app.services.email import email_service
from app.services.growth.messages import EmailContent, first_name, push_content, render_email
from app.services.growth.schedule import LAGOS, STOP_AFTER, MessageKey, UserFacts, due_message, parse_window
from app.services.growth.unsubscribe import unsubscribe_url
from app.services.push import PushResult, send_push
from app.utils.logger import get_logger

logger = get_logger(__name__)

EmailSender = Callable[[str, EmailContent, str], Awaitable[None]]
PushSender = Callable[[list[str], str, str, dict], Awaitable[PushResult]]
Summary = dict[str, dict[str, int]]  # {message: {"sent"|"skipped"|"failed"|"due": users}}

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
) -> str | None:
    """Claim and send one message. Returns its final status ("sent" / "skipped" / "failed"),
    or None if this call didn't claim it."""
    user_id = str(user_doc["_id"])
    if await _invoice_count(db, user_id) > 0:
        return None  # an invoice appeared since the facts were read
    log = MessageLogRepository(db)
    if not await log.claim(user_id, message, now):
        return None  # another run (or the verify request) got there first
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
                result = await push_sender(tokens, push.title, push.body, push.data)
                await tokens_repo.delete_tokens(result.dead_tokens)
                if result.delivered > 0:  # at least one Expo ticket came back "ok"
                    channels.append("push")
                elif result.errors:
                    failed = True  # tickets came back with errors other than a dead device
            except Exception as exc:
                failed = True
                logger.warning("Growth push %s for user %s failed: %s", message, user_id, type(exc).__name__)

    status = "sent" if channels else ("failed" if failed else "skipped")
    await log.mark(user_id, message, status, channels)
    return status


def _tally(summary: Summary, message: str, status: str | None) -> None:
    if status:
        summary.setdefault(message, {})
        summary[message][status] = summary[message].get(status, 0) + 1


async def run_once(
    db: AsyncIOMotorDatabase,
    now: datetime,
    *,
    email_sender: EmailSender | None = None,
    push_sender: PushSender | None = None,
    dry_run: bool = False,
) -> Summary:
    """One pass of the regular schedule. Returns {message: {final status: users}}; a dry run
    reports {message: {"due": users}}."""
    summary: Summary = {}
    if not dry_run and not settings.GROWTH_EMAILS_ENABLED:
        return summary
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
        if dry_run:
            _tally(summary, message, "due")
            continue
        status = await _deliver(db, user_doc, message, now, email_sender or send_email, push_sender or send_push)
        _tally(summary, message, status)
    return summary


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
    status = await _deliver(db, user_doc, "welcome", now, email_sender or send_email, send_push)
    return status is not None


def _ship_day_start_utc(ship_date: date) -> datetime:
    """Start of ``ship_date`` in Lagos time, as naive UTC."""
    return datetime.combine(ship_date, time.min, tzinfo=LAGOS).astimezone(timezone.utc).replace(tzinfo=None)


def backfill_blocked(now: datetime, force: bool = False) -> str | None:
    """Why the backfill must not run now (no ship date, or outside the Lagos send window), else None."""
    if settings.GROWTH_SHIP_DATE is None:
        return "GROWTH_SHIP_DATE is not set"
    if force:
        return None
    start, end = parse_window(settings.GROWTH_SEND_WINDOW)
    hour = now.replace(tzinfo=timezone.utc).astimezone(LAGOS).hour
    if not (start <= hour < end):
        return f"outside the send window ({settings.GROWTH_SEND_WINDOW} Lagos time); wait or pass --force"
    return None


async def run_backfill(
    db: AsyncIOMotorDatabase,
    now: datetime,
    *,
    email_sender: EmailSender | None = None,
    push_sender: PushSender | None = None,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, int]:
    """One-off Nudge 2 for users verified (or, for old rows, created) in the last 14 days and before
    GROWTH_SHIP_DATE (Lagos) with no invoices and no growth messages yet. Users who verified on or
    after ship day belong to the regular schedule and still get their welcome. Also records
    welcome/nudge1/nudge2 as skipped for the backfilled users so the regular schedule sends
    nothing else. Email opt-outs stay in: ``_deliver`` skips only their email, so push still goes.
    Refuses outside the Lagos send window unless ``force`` (a dry run is always allowed).
    Safe to run twice.
    Returns {final status: users}; a dry run reports {"due": users}."""
    summary: Summary = {}
    if not dry_run and not settings.GROWTH_EMAILS_ENABLED:
        return {}
    if backfill_blocked(now, force=force or dry_run) is not None:
        return {}
    since = now - BACKFILL_SINCE
    before = min(now, _ship_day_start_utc(settings.GROWTH_SHIP_DATE))
    in_range = {"$gte": since, "$lt": before}
    cursor = db.users.find(
        {
            "is_verified": True,
            "is_active": {"$ne": False},
            "$or": [
                {"verified_at": in_range},
                {"verified_at": None, "created_at": in_range},
            ],
        },
        _USER_FIELDS,
    )
    log = MessageLogRepository(db)
    async for user_doc in cursor:
        user_id = str(user_doc["_id"])
        if await _invoice_count(db, user_id) > 0:
            continue
        if await log.sent_times(user_id):
            continue  # already in the regular flow (or already backfilled)
        if dry_run:
            _tally(summary, "nudge2_backfill", "due")
            continue
        status = await _deliver(
            db,
            user_doc,
            "nudge2_backfill",
            now,
            email_sender or send_email,
            push_sender or send_push,
            also_skip=("welcome", "nudge1", "nudge2"),
        )
        _tally(summary, "nudge2_backfill", status)
    return summary.get("nudge2_backfill", {})


def _format(summary: Summary) -> str:
    """{"welcome": {"sent": 2, "skipped": 1}} -> "welcome sent=2 skipped=1"."""
    parts = [
        f"{message} " + " ".join(f"{status}={n}" for status, n in sorted(counts.items()))
        for message, counts in sorted(summary.items())
        if counts
    ]
    return "; ".join(parts) or "nothing due"


async def _ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """The unique message_log index is what makes overlapping runs safe; don't rely on the API having started."""
    for name in ("message_log", "push_tokens"):
        for spec in MONGO_INDEXES[name]:
            options = {k: v for k, v in spec.items() if k != "keys"}
            await db[name].create_index(spec["keys"], **options)


async def _main(backfill: bool, dry_run: bool, force: bool = False) -> None:
    client = AsyncIOMotorClient(settings.MONGODB_URI, serverSelectionTimeoutMS=5000)
    db = client[settings.MONGODB_DB_NAME]
    started = datetime.now(timezone.utc).replace(tzinfo=None)
    prefix = f"{started.isoformat(timespec='seconds')}Z nudges"
    try:
        if not dry_run and not settings.GROWTH_EMAILS_ENABLED:
            print(f"{prefix}: GROWTH_EMAILS_ENABLED is false, nothing sent")
            return
        if backfill and not dry_run:
            reason = backfill_blocked(started, force=force)
            if reason:
                print(f"{prefix} backfill: refused, {reason}")
                return
        if not dry_run:
            await _ensure_indexes(db)
        mode = " (dry run, nothing claimed or sent)" if dry_run else ""
        if backfill:
            summary = {"nudge2_backfill": await run_backfill(db, started, dry_run=dry_run, force=force)}
        else:
            summary = await run_once(db, started, dry_run=dry_run)
        print(f"{prefix}{' backfill' if backfill else ''}{mode}: {_format(summary)}")
    finally:
        client.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.jobs.nudges", description=__doc__.split("\n")[0])
    parser.add_argument("--backfill-nudge2", action="store_true", help="one-off Nudge 2 backfill (ship day)")
    parser.add_argument("--dry-run", action="store_true", help="print counts only; claim and send nothing")
    parser.add_argument("--force", action="store_true", help="let --backfill-nudge2 run outside the Lagos send window")
    args = parser.parse_args(argv)
    asyncio.run(_main(args.backfill_nudge2, args.dry_run, args.force))


if __name__ == "__main__":
    main()
