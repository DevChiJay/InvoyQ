"""
Pro subscription payments via Paystack (NGN, monthly plan ``PAYSTACK_PLAN_CODE_NGN``).

Mounted at ``/v1/payments``:

- ``POST /subscribe`` (web only) -> ``{authorization_url, reference}`` for Paystack checkout.
- ``GET /verify/{reference}`` -> asks Paystack (never the query string) and grants Pro.
- ``GET /subscription`` -> plan summary for the billing page.
- ``POST /subscription/cancel`` -> stop renewals; Pro lasts until the paid period ends.
- ``GET /subscription/update-card`` (web only) -> Paystack-hosted manage link.
- ``POST /webhook/paystack`` -> signed Paystack events, processed in the background.

When ``PAYMENTS_ENABLED`` is false the user-facing endpoints answer 503; the webhook still
checks the signature. Logs carry ids and event names only, never emails, bodies or headers.
"""
import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.db.mongo import get_database
from app.dependencies.auth import get_current_user
from app.repositories.user_repository import UserInDB, UserRepository
from app.services.paystack import PaystackClient, PaystackError, verify_signature
from app.services.plans import is_pro_active
from app.services.subscriptions import ACTIVE, CANCELLED, NON_RENEWING, SubscriptionService, event_key
from app.utils.platform import PLATFORM_HEADER, client_platform_for_limits, is_app_platform

logger = logging.getLogger(__name__)

router = APIRouter()

PURPOSE = "pro_subscription"
PENDING_STATUSES = {"ongoing", "pending", "processing", "queued"}


# --- dependencies ----------------------------------------------------------------

def require_payments() -> None:
    if not settings.PAYMENTS_ENABLED:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Payments are not available")


def get_paystack_client() -> PaystackClient:
    """Overridden in tests. Only reached after ``require_payments``, so the key is set."""
    return PaystackClient(settings.PAYSTACK_SECRET_KEY, settings.PAYSTACK_BASE_URL)


def require_web_client(request: Request) -> None:
    """The iOS/Android apps must never reach checkout or card entry (app-store rules)."""
    platform = client_platform_for_limits(request.headers.get(PLATFORM_HEADER), request.headers.get("user-agent"))
    if is_app_platform(platform):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not available in the app")


def _paystack_failed(action: str, exc: PaystackError) -> HTTPException:
    # PaystackError messages never contain the key; keep the client-facing detail generic anyway.
    logger.warning("Paystack %s failed (HTTP %s)", action, exc.status_code)
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Payment provider error, please try again")


# --- summary -------------------------------------------------------------------

def subscription_summary(user: UserInDB, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.utcnow()
    pro = is_pro_active(user, now)
    end = user.subscription_end_date
    sub_status = user.subscription_status
    renews = pro and sub_status == ACTIVE and bool(user.paystack_subscription_code)
    return {
        "plan": "pro" if pro else "free",
        "status": sub_status,
        "current_period_end": end.isoformat() if end else None,
        "next_charge_date": end.isoformat() if (renews and end) else None,
        "cancel_at_period_end": bool(pro and sub_status in (NON_RENEWING, CANCELLED)),
    }


async def _reload(db: AsyncIOMotorDatabase, user: UserInDB) -> UserInDB:
    return await UserRepository(db).get_by_id(user.id) or user


# --- endpoints -----------------------------------------------------------------

@router.post("/subscribe", dependencies=[Depends(require_payments), Depends(require_web_client)])
async def subscribe(
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    if is_pro_active(current_user) and current_user.subscription_status == ACTIVE:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You are already on Pro")

    reference = f"inq_{uuid.uuid4().hex}"
    await db.payment_attempts.insert_one({
        "reference": reference,
        "user_id": current_user.id,
        "status": "initialized",
        "created_at": datetime.utcnow(),
    })
    try:
        result = await paystack.initialize(
            email=current_user.email,
            plan_code=settings.PAYSTACK_PLAN_CODE_NGN,
            reference=reference,
            callback_url=settings.PAYSTACK_CALLBACK_URL,
            metadata={"user_id": current_user.id, "purpose": PURPOSE},
        )
    except PaystackError as exc:
        await db.payment_attempts.update_one({"reference": reference}, {"$set": {"status": "failed"}})
        raise _paystack_failed("initialize", exc)

    logger.info("Paystack checkout started: user %s, reference %s", current_user.id, reference)
    return {"authorization_url": result["authorization_url"], "reference": reference}


@router.get("/verify/{reference}", dependencies=[Depends(require_payments)])
async def verify_payment(
    reference: str,
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    """Paystack's callback carries ``?status=`` / ``?trxref=``; they are deliberately ignored."""
    attempt = await db.payment_attempts.find_one({"reference": reference})
    if not attempt or attempt.get("user_id") != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")

    try:
        data = await paystack.verify(reference)
    except PaystackError as exc:
        raise _paystack_failed("verify", exc)

    paystack_status = str(data.get("status") or "").lower()
    if paystack_status in PENDING_STATUSES:
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content={"status": "pending"})

    granted = False
    if paystack_status == "success" and data.get("reference") in (None, reference):
        granted = await SubscriptionService(db).apply_verified_charge(current_user, data)
    attempt_status = "success" if granted else (paystack_status if paystack_status not in ("", "success") else "rejected")
    await db.payment_attempts.update_one(
        {"reference": reference}, {"$set": {"status": attempt_status, "verified_at": datetime.utcnow()}}
    )
    logger.info("Paystack verify: user %s, reference %s, result %s", current_user.id, reference, attempt_status)

    summary = subscription_summary(await _reload(db, current_user))
    summary["payment_status"] = "success" if granted else "failed"
    return summary


@router.get("/subscription")
async def get_subscription(
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    return subscription_summary(await _reload(db, current_user))


@router.post("/subscription/cancel", dependencies=[Depends(require_payments)])
async def cancel_subscription(
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    user = await _reload(db, current_user)
    if not user.paystack_subscription_code or not user.paystack_email_token:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No subscription to cancel")
    if user.subscription_status == CANCELLED:
        return subscription_summary(user)

    try:
        await paystack.disable_subscription(user.paystack_subscription_code, user.paystack_email_token)
    except PaystackError as exc:
        raise _paystack_failed("disable_subscription", exc)

    # End date unchanged: Pro until the paid period ends.
    await UserRepository(db).update_paystack_subscription(user.id, subscription_status=CANCELLED)
    logger.info("Paystack subscription cancelled: user %s, subscription %s", user.id, user.paystack_subscription_code)
    return subscription_summary(await _reload(db, user))


@router.get(
    "/subscription/update-card",
    dependencies=[Depends(require_payments), Depends(require_web_client)],
)
async def update_card_link(
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    user = await _reload(db, current_user)
    if not user.paystack_subscription_code:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No subscription to update")
    try:
        url = await paystack.manage_link(user.paystack_subscription_code)
    except PaystackError as exc:
        raise _paystack_failed("manage_link", exc)
    return {"url": url}


# --- webhook -------------------------------------------------------------------

def _event_ids(event: Dict[str, Any]) -> str:
    name = event.get("event") if isinstance(event.get("event"), str) else "?"
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    return event_key(name, data) if data else name


async def process_paystack_event(db: AsyncIOMotorDatabase, event: Dict[str, Any]) -> None:
    """Background task. ``apply_event`` records the delivery in ``paystack_events`` itself."""
    try:
        await SubscriptionService(db).apply_event(event)
    except Exception as exc:
        # Exception text could carry payload values: log its type and the event key only.
        logger.error("Paystack event %s processing failed (%s)", _event_ids(event), type(exc).__name__)


@router.post("/webhook/paystack")
async def paystack_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """No auth and no rate limit: Paystack signs every delivery and retries on non-2xx."""
    raw = await request.body()
    if not verify_signature(raw, request.headers.get("x-paystack-signature"), settings.PAYSTACK_SECRET_KEY):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")
    if not isinstance(event, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid event")

    # A delivery we already finished is answered without scheduling anything. The insert of the
    # dedupe key happens once, inside apply_event.
    name, data = event.get("event"), event.get("data")
    if isinstance(name, str) and isinstance(data, dict) and data:
        done = await db.paystack_events.find_one(
            {"key": event_key(name, data), "processed_at": {"$ne": None}}, {"_id": 1}
        )
        if done:
            logger.info("Paystack webhook %s: duplicate, already processed", _event_ids(event))
            return {"status": "ok"}

    logger.info("Paystack webhook %s received", _event_ids(event))
    background_tasks.add_task(process_paystack_event, db, event)
    return {"status": "ok"}
