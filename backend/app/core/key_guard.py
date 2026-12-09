"""Startup guard for Paystack keys. Messages never include a key."""

from typing import Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)

_MODES = {"sk_test_": "test", "sk_live_": "live", "pk_test_": "test", "pk_live_": "live"}


def _mode(key: str) -> Optional[str]:
    for prefix, mode in _MODES.items():
        if key.startswith(prefix):
            return mode
    return None


def check_paystack_keys(env: str, secret: Optional[str], public: Optional[str]) -> None:
    """
    Refuse to start with unsafe Paystack keys.

    - A secret key that is neither sk_test_ nor sk_live_ is rejected.
    - A live secret key is rejected outside production.
    - Test and live keys must not be mixed (secret vs public).
    - Test keys on a production box are allowed, with a warning.
    No keys at all is fine: payments are simply off.
    """
    if not secret:
        return

    if not secret.startswith(("sk_test_", "sk_live_")):
        raise RuntimeError("PAYSTACK_SECRET_KEY must start with sk_test_ or sk_live_")
    secret_mode = _mode(secret)

    if secret_mode == "live" and env != "production":
        raise RuntimeError(f"Refusing to start: a live Paystack secret key is set while ENV={env!r}")

    if public:
        public_mode = _mode(public)
        if public_mode is None:
            raise RuntimeError("PAYSTACK_PUBLIC_KEY must start with pk_test_ or pk_live_")
        if public_mode != secret_mode:
            raise RuntimeError("Refusing to start: PAYSTACK_SECRET_KEY and PAYSTACK_PUBLIC_KEY mix test and live keys")

    if secret_mode == "test" and env == "production":
        logger.warning("Paystack test keys are configured while ENV=production; payments will not be real")
