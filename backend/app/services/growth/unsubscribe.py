"""Signed, non-expiring unsubscribe tokens: "<user_id>.<hex HMAC-SHA256(SECRET_KEY, user_id)>"."""

import hashlib
import hmac

from app.core.config import settings

_PURPOSE = b"growth-unsubscribe:"


def _sign(user_id: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), _PURPOSE + user_id.encode(), hashlib.sha256).hexdigest()


def make_unsubscribe_token(user_id: str) -> str:
    return f"{user_id}.{_sign(user_id)}"


def read_unsubscribe_token(token: str) -> str | None:
    """Return the user id if the token is genuine, else None."""
    user_id, sep, signature = (token or "").partition(".")
    if not sep or not user_id or not signature:
        return None
    if not hmac.compare_digest(signature, _sign(user_id)):
        return None
    return user_id


def unsubscribe_url(user_id: str) -> str:
    return f"{settings.APP_BASE_URL.rstrip('/')}/v1/growth/unsubscribe?token={make_unsubscribe_token(user_id)}"
