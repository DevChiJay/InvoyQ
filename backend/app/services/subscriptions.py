"""
Apply Paystack payments and webhook events to a user's Pro state.

Rules (see ``SubscriptionService``):

- ``charge.success`` for our plan (code ``PAYSTACK_PLAN_CODE_NGN``, ``PRO_PRICE_NGN_KOBO`` kobo,
  NGN) -> ``is_pro``, end date = max(existing, paid_at + 1 calendar month + 1 day buffer for
  Paystack's renewal timing). Status becomes ``active`` only if the charge moved the end date
  forward, so a retried old charge cannot undo a cancel.
- ``subscription.create`` -> store subscription code + email token; for our plan, end date =
  max(existing, next_payment_date). A new subscription code with payload status ``active``
  also sets status ``active``. It never sets ``is_pro``: granting is left to charges.
- ``subscription.not_renew`` -> ``non-renewing``; ``subscription.disable`` -> ``cancelled``;
  ``invoice.payment_failed`` -> ``attention``. The paid period is kept (not_renew / disable raise
  it to the payload's ``next_payment_date`` if it carries one; a failed payment never extends
  it), so Pro lasts until it runs out and
  ``is_pro_active()`` turns it back to Free. Ignored when they name a subscription other than
  the user's current one (a late event for an old subscription), or, for a user with no stored
  subscription, unless the payload's plan is ours.

A charge for someone who is not Pro right now (first purchase, or back after a lapse) also sets
``subscription_start_date`` to its ``paid_at`` (moves forward only); renewals leave it alone.

``subscription_next_payment_date`` stores Paystack's own next charge date when subscription.create or
a charge carries one (``subscription_summary`` shows it as the next charge, else end date minus
the buffer). It only moves forward and is never written by cancel / failed-payment events.

End dates only move forward (Mongo ``$max``), and each delivery is recorded in
``paystack_events`` under a unique key, so retried and out-of-order deliveries are safe.
Nothing here deletes data. Logs carry event names and ids only, never emails or payloads.

Payload field names are isolated in the ``_`` helpers below so they are easy to correct
against real test-mode payloads.
"""
import calendar
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional, Union

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.repositories.user_repository import UserInDB, UserRepository
from app.services.plans import is_pro_active

logger = logging.getLogger(__name__)

ACTIVE = "active"
NON_RENEWING = "non-renewing"
ATTENTION = "attention"
CANCELLED = "cancelled"

RENEWAL_BUFFER = timedelta(days=1)

CHARGE_SUCCESS = "charge.success"
SUBSCRIPTION_CREATE = "subscription.create"
SUBSCRIPTION_NOT_RENEW = "subscription.not_renew"
SUBSCRIPTION_DISABLE = "subscription.disable"
INVOICE_PAYMENT_FAILED = "invoice.payment_failed"


# --- dates -------------------------------------------------------------------

def add_one_month(dt: datetime) -> datetime:
    """Same day next calendar month, clamped to the month's last day (Jan 31 -> Feb 28/29)."""
    year, month = (dt.year + 1, 1) if dt.month == 12 else (dt.year, dt.month + 1)
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def parse_paystack_datetime(value: Any) -> Optional[datetime]:
    """Paystack ISO timestamp (``...Z`` or with an offset) -> naive UTC. None if missing or invalid."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


# --- payload parsing (field names are assumptions until checked against live test mode) ---

def _dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _customer(data: Dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    """(email lower-cased, customer_code) from ``data.customer``."""
    customer = _dict(data.get("customer"))
    email = customer.get("email")
    email = email.strip().lower() if isinstance(email, str) and email.strip() else None
    code = customer.get("customer_code")
    return email, code if isinstance(code, str) and code else None


def _plan_code(data: Dict[str, Any]) -> Optional[str]:
    """``data.plan`` is an object with ``plan_code`` in webhooks, a code string (or null) in
    /transaction/verify, which also has ``plan_object``."""
    plan = data.get("plan")
    if isinstance(plan, str) and plan:
        return plan
    code = (
        _dict(plan).get("plan_code")
        or _dict(data.get("plan_object")).get("plan_code")
        or _dict(_dict(data.get("subscription")).get("plan")).get("plan_code")  # invoice.* events
    )
    return code if isinstance(code, str) and code else None


def _subscription_code(data: Dict[str, Any]) -> Optional[str]:
    """``data.subscription_code`` (subscription.* events) or ``data.subscription.subscription_code``
    (invoice.* events)."""
    code = data.get("subscription_code") or _dict(data.get("subscription")).get("subscription_code")
    return code if isinstance(code, str) and code else None


def _paid_at(data: Dict[str, Any]) -> Optional[datetime]:
    return parse_paystack_datetime(data.get("paid_at") or data.get("paidAt"))


def _next_payment_date(data: Dict[str, Any]) -> Optional[datetime]:
    """``data.next_payment_date`` (subscription.*) or ``data.subscription.next_payment_date`` (invoice.*)."""
    return parse_paystack_datetime(
        data.get("next_payment_date") or _dict(data.get("subscription")).get("next_payment_date")
    )


def _metadata_user_id(data: Dict[str, Any]) -> Optional[str]:
    """``data.metadata.user_id`` set at initialize. Paystack may echo metadata as a JSON string."""
    metadata = data.get("metadata")
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except ValueError:
            return None
    user_id = _dict(metadata).get("user_id")
    return user_id if isinstance(user_id, str) and ObjectId.is_valid(user_id) else None


def _email_token(data: Dict[str, Any]) -> Optional[str]:
    token = data.get("email_token")
    return token if isinstance(token, str) and token else None


def _is_our_pro_charge(data: Dict[str, Any]) -> bool:
    """A successful charge for exactly our plan, price and currency."""
    if not settings.PAYSTACK_PLAN_CODE_NGN:
        return False
    if str(data.get("status") or "").lower() != "success":
        return False
    try:
        amount = int(data.get("amount"))
    except (TypeError, ValueError):
        return False
    return (
        amount == settings.PRO_PRICE_NGN_KOBO
        and str(data.get("currency") or "").upper() == "NGN"
        and _is_our_plan(_plan_code(data))
    )


def _is_our_plan(code: Optional[str]) -> bool:
    return bool(code) and code == settings.PAYSTACK_PLAN_CODE_NGN


def event_key(name: str, data: Dict[str, Any]) -> str:
    """Dedupe key: Paystack events carry no top-level id."""
    ident = data.get("id") or data.get("subscription_code") or data.get("invoice_code")
    if ident is None or ident == "":
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:32]
        ident = f"sha256:{digest}"
    return f"{name}:{ident}"


# --- service -----------------------------------------------------------------

class SubscriptionService:
    def __init__(
        self,
        db: AsyncIOMotorDatabase,
        now: Optional[Union[Callable[[], datetime], datetime]] = None,
    ):
        self.db = db
        self.users = UserRepository(db)
        self.events = db.paystack_events
        self._now = now

    def now(self) -> datetime:
        if self._now is None:
            return datetime.utcnow()
        return self._now() if callable(self._now) else self._now

    # Public API

    async def apply_verified_charge(self, user: UserInDB, verify_data: Dict[str, Any]) -> bool:
        """Grant Pro from the ``data`` of /transaction/verify for a known user. True if granted."""
        data = _dict(verify_data)
        if not _is_our_pro_charge(data):
            logger.info("Paystack verify for user %s is not a Pro charge; ignored", user.id)
            return False
        await self._grant_from_charge(user, data)
        return True

    async def apply_event(self, event: Dict[str, Any]) -> None:
        """Apply one verified webhook event. Unknown events and unknown users are ignored."""
        event = _dict(event)
        name = event.get("event")
        data = _dict(event.get("data"))
        handler = self._handlers().get(name) if isinstance(name, str) else None
        if handler is None or not data:
            logger.info("Paystack event %s ignored", name if isinstance(name, str) else "?")
            return

        key = event_key(name, data)
        now = self.now()
        try:
            await self.events.insert_one({"key": key, "event": name, "received_at": now, "processed_at": None})
        except DuplicateKeyError:
            existing = await self.events.find_one({"key": key}) or {}
            if existing.get("processed_at"):
                logger.info("Paystack event %s already processed; skipped", key)
                return
            # Seen but never finished (crash or concurrent delivery). Handlers are idempotent.

        try:
            await handler(data)
        except Exception:
            # Let Paystack's retry reprocess it.
            await self.events.delete_one({"key": key, "processed_at": None})
            raise
        await self.events.update_one({"key": key}, {"$set": {"processed_at": self.now()}})

    # Internals

    def _handlers(self):
        return {
            CHARGE_SUCCESS: self._on_charge_success,
            SUBSCRIPTION_CREATE: self._on_subscription_create,
            SUBSCRIPTION_NOT_RENEW: lambda d: self._on_status_change(SUBSCRIPTION_NOT_RENEW, d, NON_RENEWING),
            SUBSCRIPTION_DISABLE: lambda d: self._on_status_change(SUBSCRIPTION_DISABLE, d, CANCELLED),
            INVOICE_PAYMENT_FAILED: lambda d: self._on_status_change(INVOICE_PAYMENT_FAILED, d, ATTENTION),
        }

    async def _find_user(self, data: Dict[str, Any], use_metadata: bool = False) -> Optional[UserInDB]:
        """By ``metadata.user_id`` (charges only), then subscription code, then customer code,
        then customer email."""
        email, customer_code = _customer(data)
        if use_metadata:
            user_id = _metadata_user_id(data)
            if user_id:
                user = await self.users.get_by_id(user_id)
                if user:
                    return user
        sub_code = _subscription_code(data)
        if sub_code:
            user = await self.users.get_by_paystack_subscription_code(sub_code)
            if user:
                return user
        if customer_code:
            user = await self.users.get_by_paystack_customer_code(customer_code)
            if user:
                return user
        if email:
            user = await self.users.get_by_email(email)
            if user and customer_code and user.paystack_customer_code and user.paystack_customer_code != customer_code:
                logger.info(
                    "Paystack customer %s matched user %s by email; replaces stored customer %s",
                    customer_code, user.id, user.paystack_customer_code,
                )
            return user
        return None

    async def _grant_from_charge(self, user: UserInDB, data: Dict[str, Any]) -> None:
        _, customer_code = _customer(data)
        paid_at = _paid_at(data) or self.now()
        fields: Dict[str, Any] = {"is_pro": True}
        if customer_code:
            fields["paystack_customer_code"] = customer_code
        fields["next_payment_date_at_least"] = _next_payment_date(data)
        if not is_pro_active(user, self.now()):
            # A charge that starts a new period (first purchase, or back after a lapse). Renewals
            # while Pro leave the start date alone. Feeds /v1/stats/overview pro.new_in_range.
            fields["start_date_at_least"] = paid_at
        if user.is_pro and user.subscription_end_date is None:
            # An admin grant with no end date: setting one would shorten it.
            await self.users.update_paystack_subscription(user.id, subscription_status=ACTIVE, **fields)
        else:
            # Status "active" only if this charge extends the period (not a retried old one).
            await self.users.update_paystack_subscription(
                user.id,
                end_date_at_least=add_one_month(paid_at) + RENEWAL_BUFFER,
                status_if_extended=ACTIVE,
                **fields,
            )
        logger.info("Paystack charge applied: user %s, reference %s", user.id, data.get("reference"))

    async def _on_charge_success(self, data: Dict[str, Any]) -> None:
        if not _is_our_pro_charge(data):
            logger.info("Paystack charge.success %s is not a Pro charge; ignored", data.get("id"))
            return
        user = await self._find_user(data, use_metadata=True)
        if not user:
            logger.info("Paystack charge.success %s: no matching user; ignored", data.get("id"))
            return
        await self._grant_from_charge(user, data)

    async def _on_subscription_create(self, data: Dict[str, Any]) -> None:
        sub_code = _subscription_code(data)
        plan = _plan_code(data)
        if not sub_code or not _is_our_plan(plan):
            logger.info("Paystack subscription.create %s not for our plan; ignored", sub_code)
            return
        user = await self._find_user(data)
        if not user:
            logger.info("Paystack subscription.create %s: no matching user; ignored", sub_code)
            return
        _, customer_code = _customer(data)
        fields: Dict[str, Any] = {"paystack_subscription_code": sub_code}
        token = _email_token(data)
        if token:
            fields["paystack_email_token"] = token
        if customer_code:
            fields["paystack_customer_code"] = customer_code
        if sub_code != user.paystack_subscription_code and str(data.get("status") or "").lower() == ACTIVE:
            fields["subscription_status"] = ACTIVE
        # Only our plan may raise the end date; never set is_pro here (charges grant Pro).
        end = _next_payment_date(data) if _is_our_plan(plan) else None
        if user.is_pro and user.subscription_end_date is None:
            end = None
        await self.users.update_paystack_subscription(
            user.id,
            end_date_at_least=end,
            next_payment_date_at_least=_next_payment_date(data) if _is_our_plan(plan) else None,
            **fields,
        )
        logger.info("Paystack subscription.create applied: user %s, subscription %s", user.id, sub_code)

    async def _on_status_change(self, name: str, data: Dict[str, Any], status: str) -> None:
        sub_code = _subscription_code(data)
        # Another service shares this Paystack account and may share customers. Without our plan code,
        # only a subscription we already know is ours; never match on the customer or email.
        if _is_our_plan(_plan_code(data)):
            user = await self._find_user(data)
        else:
            user = await self.users.get_by_paystack_subscription_code(sub_code) if sub_code else None
        if not user:
            logger.info("Paystack %s %s: no matching user; ignored", name, sub_code)
            return
        current = user.paystack_subscription_code
        if current and sub_code and sub_code != current:
            logger.info("Paystack %s for old subscription %s (user %s); ignored", name, sub_code, user.id)
            return
        end = None
        # not_renew / disable carry the paid period's end, so they may raise it. A failed renewal
        # never extends Pro (grace is the paid period only), whatever next_payment_date it carries.
        if (
            name != INVOICE_PAYMENT_FAILED
            and current and sub_code == current
            and not (user.is_pro and user.subscription_end_date is None)
        ):
            end = _next_payment_date(data)
        await self.users.update_paystack_subscription(user.id, end_date_at_least=end, subscription_status=status)
        logger.info("Paystack %s applied: user %s, subscription %s", name, user.id, sub_code)
