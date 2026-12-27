"""
Get paid: the vendor's own bank account, mounted at ``/v1/payouts``.

The vendor submits bank details; an admin attaches a Paystack subaccount (``api/v1/admin/payouts.py``,
rules in ``services/payouts.py``). The vendor only ever gets the last 4 digits back. With
``PAYOUT_AUTO_CREATE`` on, the subaccount is created and activated here instead.
"""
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
from app.services import payouts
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
    account_name: str = Field(..., min_length=1, max_length=200, description="The looked-up name the vendor confirmed, or typed")


class SeenRequest(BaseModel):
    references: List[str] = Field(..., max_length=50)


async def _list_banks(paystack: PaystackClient) -> List[Dict[str, Any]]:
    now = datetime.utcnow()
    if not _banks["at"] or now - _banks["at"] > BANKS_TTL:
        try:
            _banks.update(items=await paystack.list_banks(), at=now)
        except PaystackError as exc:
            if not _banks["items"]:
                raise _paystack_failed("list banks", exc)
    return _banks["items"]


async def _resolve(paystack: PaystackClient, body: AccountRequest) -> Optional[str]:
    """The account's name, or None when the lookup itself isn't working and the vendor must type it."""
    try:
        return await paystack.resolve_account(body.account_number, body.bank_code)
    except PaystackError as exc:
        if exc.status_code in (400, 404, 422):
            raise HTTPException(status_code=400, detail="We couldn't find that account. Check the bank and account number.")
        logger.warning("Account-name lookup unavailable (HTTP %s)", exc.status_code)
        return None


async def _status(request: Request, db: AsyncIOMotorDatabase, user: UserInDB) -> Dict[str, Any]:
    account = (await db.payout_accounts.find_one({"user_id": user.id}) if settings.PAYMENT_LINKS_ENABLED else None) or {}
    active = account if payouts.is_active(account) else {}
    waiting = account.get("request") or {}
    fresh = await UserRepository(db).get_by_id(user.id) or user
    pro = is_pro_active(fresh)
    result: Dict[str, Any] = {
        "available": settings.PAYMENT_LINKS_ENABLED,
        "status": payouts.vendor_status(account),
        "reason": account.get("off_reason") or waiting.get("reason"),  # new details clear off_reason, so it is the newer one
        # The account payments go to now, and the details waiting for approval (both for a bank change)
        "account": {k: active[k] for k in ("bank_name", "account_name", "account_last4")} if active else None,
        "request": {k: waiting[k] for k in ("status", "bank_name", "account_name", "account_last4")} if waiting else None,
        "fee_percent": "0" if pro else str(settings.PAYMENT_LINK_FEE_PERCENT),
        "fee_cap": str(settings.PAYMENT_LINK_FEE_CAP_KOBO // 100),
        "paystack_fee_text": PAYSTACK_FEE_TEXT,
    }
    platform = client_platform_for_limits(request.headers.get(PLATFORM_HEADER), request.headers.get("user-agent"))
    if not is_app_platform(platform):  # the apps state the fee but never mention plans
        result["pro_removes_fee"] = not pro
    return result


@router.get("")
async def get_payouts(
    request: Request, db: AsyncIOMotorDatabase = Depends(get_database), user: UserInDB = Depends(get_current_user)
):
    return await _status(request, db, user)


@router.get("/banks", dependencies=[Depends(require_payment_links)])
async def get_banks(user: UserInDB = Depends(get_current_user), paystack: PaystackClient = Depends(get_paystack_client)):
    return {"items": [{"name": b["name"], "code": b["code"]} for b in await _list_banks(paystack)]}


@router.post("/resolve", dependencies=[Depends(resolve_limiter.dependency()), Depends(require_payment_links)])
async def resolve_account(
    body: AccountRequest,
    user: UserInDB = Depends(get_current_user),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    return {"account_name": await _resolve(paystack, body)}


@router.put("", dependencies=[Depends(resolve_limiter.dependency()), Depends(require_payment_links)])
async def submit_details(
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
    # Look the name up again: when Paystack knows it, it must be the one the vendor said yes to.
    name = await _resolve(paystack, body)
    typed = " ".join(body.account_name.split())
    if name and " ".join(name.split()).casefold() != typed.casefold():
        raise HTTPException(status_code=409, detail="The account name doesn't match. Check the account again.")

    before = await db.payout_accounts.find_one({"user_id": user.id})
    is_change = payouts.is_active(before)
    saved = await payouts.submit_request(
        db, user.id, bank=bank, account_number=body.account_number, account_name=name or typed, name_checked=bool(name)
    )
    background_tasks.add_task(payouts.email_submitted, user, business_name(user), saved, is_change)
    if settings.PAYOUT_AUTO_CREATE and name:
        await _auto_create(db, paystack, user, saved, background_tasks)
    return await _status(request, db, user)


async def _auto_create(
    db: AsyncIOMotorDatabase, paystack: PaystackClient, user: UserInDB, saved: Dict[str, Any], background_tasks: BackgroundTasks
) -> None:
    """Always a new subaccount: updating the old one would move payments before the checks pass.
    If anything fails, the request simply waits for an admin."""
    try:
        code = await paystack.create_subaccount(
            business_name=business_name(user), settlement_bank=saved["bank_code"], account_number=saved["account_number"]
        )
        before = await payouts.approve(db, paystack, user.id, saved["id"], code, approved_by="auto")
    except (PaystackError, payouts.ApprovalError) as exc:
        logger.error("Automatic payout setup for user %s failed (%s); left for an admin", user.id, type(exc).__name__)
        return
    if not before.get("subaccount_code"):
        await log_product_event(db, PAYOUTS_CONNECTED, user.id)
    background_tasks.add_task(payouts.email_approved, user, saved)


@router.delete("")
async def disconnect(
    request: Request, db: AsyncIOMotorDatabase = Depends(get_database), user: UserInDB = Depends(get_current_user)
):
    """Pay links stop at once and waiting details are dropped. Starting again needs a new approval."""
    await db.payout_accounts.update_one(
        {"user_id": user.id},
        {"$set": {"active": False, "updated_at": datetime.utcnow()}, "$unset": {"request": "", "off_reason": ""}},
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
