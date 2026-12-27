"""
Pro subscription payments via Paystack (NGN, monthly plan ``PAYSTACK_PLAN_CODE_NGN``).

Mounted at ``/v1/payments``:

- ``POST /subscribe`` (web only) -> ``{authorization_url, reference}`` for Paystack checkout.
- ``GET /verify/{reference}`` -> asks Paystack (never the query string) and grants Pro.
- ``GET /subscription`` -> plan summary for the billing page.
- ``POST /subscription/cancel`` -> stop renewals; Pro lasts until the paid period ends.
- ``GET /subscription/update-card`` (web only) -> Paystack-hosted manage link.
- ``POST /webhook/paystack`` -> signed Paystack events, processed in the background; invoice
  payments (reference ``INVPAY-``) are applied before answering, see ``services/invoice_payments.py``.

When ``PAYMENTS_ENABLED`` is false the user-facing endpoints answer 503; the webhook still
checks the signature. Logs carry ids and event names only, never emails, bodies or headers.
"""
import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.db.mongo import get_database
from app.dependencies.auth import get_current_user
from app.repositories.user_repository import UserInDB, UserRepository
from app.services.invoice_payments import (
    MISMATCH, SUCCESS, InvoicePaymentService, is_invoice_reference,
)
from app.services.paystack import PaystackClient, PaystackError, verify_signature
from app.services.plans import is_pro_active
from app.services.subscriptions import (
    ACTIVE, ATTENTION, CANCELLED, CHARGE_SUCCESS, NON_RENEWING, RENEWAL_BUFFER, SubscriptionService, event_key,
)
from app.utils.platform import PLATFORM_HEADER, client_platform_for_limits, is_app_platform

logger = logging.getLogger(__name__)

router = APIRouter()

PURPOSE = "pro_subscription"
PENDING_STATUSES = {"ongoing", "pending", "processing", "queued"}
# Paystack still charges these subscriptions; a second checkout would mean a double charge.
RENEWING_STATUSES = {ACTIVE, ATTENTION}
CHECKOUT_REUSE_WINDOW = timedelta(minutes=10)


# --- dependencies ----------------------------------------------------------------

def require_payments() -> None:
    if not settings.PAYMENTS_ENABLED:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Payments are not available")


def get_paystack_client() -> PaystackClient:
    """Overridden in tests. Only reached after ``require_payments``, so the key is set."""
    return PaystackClient(settings.PAYSTACK_SECRET_KEY, settings.PAYSTACK_BASE_URL)


def get_webhook_paystack_client(request: Request) -> Optional[PaystackClient]:
    """The webhook must answer 401 (not fail) when no key is set, so build the client only if there is one."""
    if not settings.PAYSTACK_SECRET_KEY:
        return None
    return request.app.dependency_overrides.get(get_paystack_client, get_paystack_client)()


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
    next_charge = None
    if renews and end:
        # Paystack's own date while it is still ahead and inside the paid period; otherwise
        # (not stored, or stale after a renewal) the end date minus the renewal buffer.
        stored = user.subscription_next_payment_date
        next_charge = stored if stored and now <= stored <= end else end - RENEWAL_BUFFER
    return {
        "plan": "pro" if pro else "free",
        "status": sub_status,
        "current_period_end": end.isoformat() if end else None,
        "next_charge_date": next_charge.isoformat() if next_charge else None,
        "cancel_at_period_end": bool(pro and sub_status in (NON_RENEWING, CANCELLED)),
        # Paystack still charges (or retries) a stored subscription: /subscribe answers 409 and the
        # way forward is "Update card", even when our paid period has lapsed (a failed renewal,
        # or a renewal webhook that never arrived).
        "has_open_subscription": bool(user.paystack_subscription_code and sub_status in RENEWING_STATUSES),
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
    user = await _reload(db, current_user)
    if user.paystack_subscription_code and user.subscription_status in RENEWING_STATUSES:
        # Regardless of end date: Paystack will keep charging (or retrying) this subscription.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have a Pro subscription. Update your card, or wait for the next charge to go through.",
        )
    if is_pro_active(user) and user.subscription_status == ACTIVE:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You are already on Pro")

    now = datetime.utcnow()
    recent = await db.payment_attempts.find_one(
        {
            "user_id": user.id,
            "status": "initialized",
            "created_at": {"$gte": now - CHECKOUT_REUSE_WINDOW},
            "authorization_url": {"$type": "string"},
        },
        sort=[("created_at", -1)],
    )
    if recent:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "detail": "A checkout is already open. Continue with it.",
                "authorization_url": recent["authorization_url"],
                "reference": recent["reference"],
            },
        )

    reference = f"inq_{uuid.uuid4().hex}"
    await db.payment_attempts.insert_one({
        "reference": reference,
        "user_id": user.id,
        "status": "initialized",
        "created_at": now,
    })
    try:
        result = await paystack.initialize(
            email=user.email,
            plan_code=settings.PAYSTACK_PLAN_CODE_NGN,
            reference=reference,
            callback_url=settings.PAYSTACK_CALLBACK_URL,
            metadata={"user_id": user.id, "purpose": PURPOSE},
        )
    except PaystackError as exc:
        await db.payment_attempts.update_one({"reference": reference}, {"$set": {"status": "failed"}})
        raise _paystack_failed("initialize", exc)

    await db.payment_attempts.update_one(
        {"reference": reference}, {"$set": {"authorization_url": result["authorization_url"]}}
    )

    logger.info("Paystack checkout started: user %s, reference %s", user.id, reference)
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
    """Background task. ``apply_event`` records the delivery in ``paystack_events`` itself.

    Paystack already got its 200, so it will not retry. A failure is kept in
    ``paystack_events_failed`` (``apply_event`` has dropped the dedupe key) for
    ``scripts/replay_paystack_event.py --failed-key``.
    """
    try:
        await SubscriptionService(db).apply_event(event)
    except Exception as exc:
        key = _event_ids(event)
        # Exception text could carry payload values: log its type and the event key only.
        logger.error("Paystack event %s processing failed (%s)", key, type(exc).__name__)
        name = event.get("event") if isinstance(event.get("event"), str) else None
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        try:
            await db.paystack_events_failed.insert_one({
                "key": key,
                "event": name,
                "data": data,
                "error_type": type(exc).__name__,
                "created_at": datetime.utcnow(),
            })
        except Exception as store_exc:
            logger.error("Paystack event %s could not be kept for replay (%s)", key, type(store_exc).__name__)


async def process_invoice_charge(
    db: AsyncIOMotorDatabase, event: Dict[str, Any], paystack: PaystackClient, background_tasks: BackgroundTasks
) -> None:
    """Apply an invoice payment before answering. Raises 503 when it can't be confirmed yet, so
    Paystack sends the event again; the event is also kept for the recovery scripts."""
    data = event["data"]
    key, reference = event_key(CHARGE_SUCCESS, data), data["reference"]
    service = InvoicePaymentService(db, paystack)
    try:
        result = await service.settle(reference)
        if result not in (None, SUCCESS, MISMATCH):
            raise PaystackError(f"verify answered {result}")
    except Exception as exc:
        logger.error("Paystack event %s processing failed (%s)", key, type(exc).__name__)
        await db.paystack_events_failed.update_one(
            {"key": key, "resolved_at": None},
            {
                "$set": {"error_type": type(exc).__name__},
                "$setOnInsert": {"event": CHARGE_SUCCESS, "data": data, "created_at": datetime.utcnow()},
            },
            upsert=True,
        )
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Try again later")
    now = datetime.utcnow()
    await db.paystack_events.update_one(
        {"key": key},
        {"$set": {"processed_at": now}, "$setOnInsert": {"event": CHARGE_SUCCESS, "received_at": now}},
        upsert=True,
    )
    await db.paystack_events_failed.update_many({"key": key, "resolved_at": None}, {"$set": {"resolved_at": now}})
    if result in (SUCCESS, MISMATCH):
        background_tasks.add_task(service.notify, reference)


@router.post("/webhook/paystack")
async def paystack_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database),
    paystack: Optional[PaystackClient] = Depends(get_webhook_paystack_client),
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
    if name == CHARGE_SUCCESS and isinstance(data, dict) and is_invoice_reference(data.get("reference")):
        await process_invoice_charge(db, event, paystack, background_tasks)
        return {"status": "ok"}
    background_tasks.add_task(process_paystack_event, db, event)
    return {"status": "ok"}
