"""
Get paid: connect the vendor's own bank account, mounted at ``/v1/payouts``.

Connecting creates (or updates) a Paystack subaccount that settles straight to that bank. The
account number goes to Paystack and is never stored or logged here; we keep its last 4 digits.
"""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.api.v1.pay import require_payment_links
from app.api.v1.payments import _paystack_failed, get_paystack_client
from app.core.config import settings
from app.core.rate_limiter import InMemoryRateLimiter
from app.db.mongo import get_database
from app.dependencies.auth import get_current_user
from app.repositories.user_repository import UserInDB, UserRepository
from app.services.email import email_service
from app.services.invoice_payments import PAYOUTS_CONNECTED, SUCCESS, business_name, log_product_event
from app.services.paystack import PaystackClient, PaystackError
from app.services.plans import is_pro_active
from app.utils.platform import PLATFORM_HEADER, client_platform_for_limits, is_app_platform

logger = logging.getLogger(__name__)
router = APIRouter()

resolve_limiter = InMemoryRateLimiter(max_requests=10, window_minutes=1)
BANKS_TTL = timedelta(hours=24)
NOTICE_WINDOW = timedelta(days=30)
# Checked against test-mode charges on 2026-12-22. Served from here so a price change needs no app update.
PAYSTACK_FEE_TEXT = (
    "Paystack fee: 1.5% + ₦100, never more than ₦2,000. The ₦100 is waived under ₦2,500. International cards cost more."
)
_banks: Dict[str, Any] = {"at": None, "items": []}


def reset_bank_cache() -> None:
    _banks.update(at=None, items=[])


class AccountRequest(BaseModel):
    bank_code: str = Field(..., pattern=r"^[A-Za-z0-9]{2,12}$")
    account_number: str = Field(..., pattern=r"^\d{10}$")


class ConnectRequest(AccountRequest):
    account_name: str = Field(..., min_length=1, max_length=200, description="The resolved name the vendor confirmed")


class SeenRequest(BaseModel):
    references: List[str] = Field(..., max_length=50)


async def _list_banks(paystack: PaystackClient) -> List[Dict[str, str]]:
    now = datetime.utcnow()
    if not _banks["at"] or now - _banks["at"] > BANKS_TTL:
        try:
            _banks.update(items=await paystack.list_banks(), at=now)
        except PaystackError as exc:
            if not _banks["items"]:
                raise _paystack_failed("list banks", exc)
    return _banks["items"]


async def _resolve(paystack: PaystackClient, body: AccountRequest) -> str:
    try:
        return await paystack.resolve_account(body.account_number, body.bank_code)
    except PaystackError as exc:
        if exc.status_code in (400, 404, 422):
            raise HTTPException(status_code=400, detail="We couldn't find that account. Check the bank and account number.")
        raise _paystack_failed("resolve account", exc)


async def _status(request: Request, db: AsyncIOMotorDatabase, user: UserInDB) -> Dict[str, Any]:
    account = await db.payout_accounts.find_one({"user_id": user.id, "active": True}) if settings.PAYMENT_LINKS_ENABLED else None
    fresh = await UserRepository(db).get_by_id(user.id) or user
    pro = is_pro_active(fresh)
    result: Dict[str, Any] = {
        "available": settings.PAYMENT_LINKS_ENABLED,
        "connected": bool(account),
        "bank_code": account["bank_code"] if account else None,
        "bank_name": account["bank_name"] if account else None,
        "account_name": account["account_name"] if account else None,
        "account_last4": account["account_last4"] if account else None,
        "fee_percent": "0" if pro else str(settings.PAYMENT_LINK_FEE_PERCENT),
        "fee_cap": str(settings.PAYMENT_LINK_FEE_CAP_KOBO // 100),
        "paystack_fee_text": PAYSTACK_FEE_TEXT,
    }
    platform = client_platform_for_limits(request.headers.get(PLATFORM_HEADER), request.headers.get("user-agent"))
    if not is_app_platform(platform):  # the apps state the fee but never mention plans
        result["pro_removes_fee"] = not pro
    return result


async def _send_changed_email(user: UserInDB, bank_name: str, account_name: str, last4: str) -> None:
    try:
        await asyncio.to_thread(
            email_service.send_payout_account_changed, user.email,
            bank_name=bank_name, account_name=account_name, last4=last4,
            url=f"{settings.FRONTEND_URL.rstrip('/')}/dashboard/settings?tab=get-paid",
        )
    except Exception as exc:
        logger.error("Payout change email for user %s failed (%s)", user.id, type(exc).__name__)


@router.get("")
async def get_payouts(
    request: Request, db: AsyncIOMotorDatabase = Depends(get_database), user: UserInDB = Depends(get_current_user)
):
    return await _status(request, db, user)


@router.get("/banks", dependencies=[Depends(require_payment_links)])
async def get_banks(user: UserInDB = Depends(get_current_user), paystack: PaystackClient = Depends(get_paystack_client)):
    return {"items": await _list_banks(paystack)}


@router.post("/resolve", dependencies=[Depends(resolve_limiter.dependency()), Depends(require_payment_links)])
async def resolve_account(
    body: AccountRequest,
    user: UserInDB = Depends(get_current_user),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    return {"account_name": await _resolve(paystack, body)}


@router.put("", dependencies=[Depends(resolve_limiter.dependency()), Depends(require_payment_links)])
async def connect(
    body: ConnectRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database),
    user: UserInDB = Depends(get_current_user),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    bank = next((b for b in await _list_banks(paystack) if b["code"] == body.bank_code), None)
    if not bank:
        raise HTTPException(status_code=400, detail="Choose a bank from the list")
    # Resolve again: the name saved is Paystack's, and must be the one the vendor said yes to.
    name = await _resolve(paystack, body)
    if " ".join(name.split()).casefold() != " ".join(body.account_name.split()).casefold():
        raise HTTPException(status_code=409, detail="The account name has changed. Check the account again.")

    existing = await db.payout_accounts.find_one({"user_id": user.id})
    code: Optional[str] = existing.get("subaccount_code") if existing else None
    details = {
        "business_name": business_name(user), "settlement_bank": body.bank_code, "account_number": body.account_number,
    }
    try:
        if code:
            await paystack.update_subaccount(code, **details)
        else:
            code = await paystack.create_subaccount(**details)
    except PaystackError as exc:
        raise _paystack_failed("save subaccount", exc)

    now = datetime.utcnow()
    last4 = body.account_number[-4:]
    await db.payout_accounts.update_one(
        {"user_id": user.id},
        {
            "$set": {
                "subaccount_code": code, "bank_code": body.bank_code, "bank_name": bank["name"],
                "account_last4": last4, "account_name": name, "active": True, "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    if not existing or not existing.get("active"):
        await log_product_event(db, PAYOUTS_CONNECTED, user.id)
    background_tasks.add_task(_send_changed_email, user, bank["name"], name, last4)
    logger.info("Payout account saved: user %s, subaccount %s", user.id, code)
    return await _status(request, db, user)


@router.delete("")
async def disconnect(
    request: Request, db: AsyncIOMotorDatabase = Depends(get_database), user: UserInDB = Depends(get_current_user)
):
    """Pay links stop at once. The subaccount code is kept, so connecting again reuses it."""
    await db.payout_accounts.update_one(
        {"user_id": user.id}, {"$set": {"active": False, "updated_at": datetime.utcnow()}}
    )
    return await _status(request, db, user)


@router.get("/notices")
async def get_notices(db: AsyncIOMotorDatabase = Depends(get_database), user: UserInDB = Depends(get_current_user)):
    """Payments the vendor hasn't dismissed yet, for the dashboard's "Payment received" notice."""
    rows = db.invoice_payments.find(
        {"user_id": user.id, "status": SUCCESS, "seen_at": None, "paid_at": {"$gte": datetime.utcnow() - NOTICE_WINDOW}}
    ).sort("paid_at", -1).limit(20)
    return {"items": [
        {
            "reference": r["reference"],
            "invoice_id": None if r.get("invoice_deleted") else r["invoice_id"],
            "invoice_number": r["invoice_number"],
            "amount": f"{r['amount_kobo'] / 100:.2f}",
            "currency": r["currency"],
            "paid_at": f"{r['paid_at'].isoformat()}Z",
        }
        async for r in rows
    ]}


@router.post("/notices/seen", status_code=204)
async def mark_seen(
    body: SeenRequest, db: AsyncIOMotorDatabase = Depends(get_database), user: UserInDB = Depends(get_current_user)
):
    await db.invoice_payments.update_many(
        {"user_id": user.id, "reference": {"$in": body.references}}, {"$set": {"seen_at": datetime.utcnow()}}
    )
