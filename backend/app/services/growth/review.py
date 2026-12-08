"""When to ask for an in-app store review."""

from datetime import datetime, timedelta
from typing import Optional

REVIEW_AFTER_SAVES = 3
REVIEW_COOLDOWN = timedelta(days=90)


def should_request_review(saved_count: int, last_requested_at: Optional[datetime], now: datetime) -> bool:
    """Ask once the user has created 3 invoices in the app, then at most once every 90 days."""
    if saved_count < REVIEW_AFTER_SAVES:
        return False
    return last_requested_at is None or now - last_requested_at >= REVIEW_COOLDOWN
