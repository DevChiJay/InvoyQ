"""Pure scheduling rules for the welcome + first-invoice nudge messages.

No I/O. All datetimes are naive UTC (the repo convention); they are converted to
Africa/Lagos only to decide the send window and the "one per calendar day" rule.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

MessageKey = Literal["welcome", "nudge1", "nudge2", "nudge2_backfill"]

LAGOS = ZoneInfo("Africa/Lagos")
DEFAULT_WINDOW = (9, 19)
STOP_AFTER = timedelta(days=7)
NUDGE1_AFTER = timedelta(hours=24)
NUDGE2_AFTER = timedelta(hours=72)


@dataclass
class UserFacts:
    verified_at: datetime | None
    is_verified: bool
    invoice_count: int
    email_opt_out: bool
    sent: dict[MessageKey, datetime] = field(default_factory=dict)  # UTC send times


def parse_window(value: str) -> tuple[int, int]:
    """Parse "09-19" into (9, 19): Lagos hours, start inclusive, end exclusive."""
    start, end = value.split("-")
    return int(start), int(end)


def _to_lagos(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(LAGOS)


def due_message(
    f: UserFacts,
    now: datetime,
    ship_date: date | None,
    window: tuple[int, int] = DEFAULT_WINDOW,
) -> MessageKey | None:
    """Return the message to send to this user right now, or None.

    Fails closed: with no ship_date nobody is eligible. Opt-out is not checked
    here; it blocks email only and the sender decides per channel.
    """
    if ship_date is None:
        return None
    if not f.is_verified or f.verified_at is None:
        return None
    if f.invoice_count > 0:
        return None
    if now > f.verified_at + STOP_AFTER:
        return None

    now_local = _to_lagos(now)
    if any(_to_lagos(t).date() == now_local.date() for t in f.sent.values()):
        return None
    start, end = window
    if not (start <= now_local.hour < end):
        return None

    if _to_lagos(f.verified_at).date() < ship_date:
        return None  # backfill is handled separately

    if "welcome" not in f.sent:
        return "welcome"
    if "nudge1" not in f.sent and now >= f.verified_at + NUDGE1_AFTER:
        return "nudge1"
    if (
        "nudge2" not in f.sent
        and "nudge2_backfill" not in f.sent
        and now >= f.verified_at + NUDGE2_AFTER
    ):
        return "nudge2"
    return None
