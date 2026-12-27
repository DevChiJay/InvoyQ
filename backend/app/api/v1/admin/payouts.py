"""
Admin approval of payout details, mounted at ``/v1/admin/payouts``.

Answers that carry full bank details are built as responses, not HTTPExceptions: the app logs the
detail of every HTTPException.
"""
from datetime import datetime
from typing import Any, Dict, Optional

from bson import ObjectId
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.api.v1.pay import require_payment_links
from app.api.v1.payments import get_paystack_client
from app.core.config import settings
from app.db.mongo import get_database
from app.dependencies.auth import get_current_admin_user
from app.repositories.user_repository import UserInDB, UserRepository
from app.services import payouts
from app.services.invoice_payments import PAYOUTS_CONNECTED, business_name, log_product_event
from app.services.paystack import PaystackClient, paystack_mode

router = APIRouter()


class ApproveRequest(BaseModel):
    request_id: str = Field(..., max_length=64)
    subaccount_code: str = Field(..., max_length=64)
    confirmed: bool = Field(False, description="The admin compared the details by hand; only used if Paystack can't be asked")


class NeedsFixingRequest(BaseModel):
    request_id: str = Field(..., max_length=64)
    reason: str = Field(..., min_length=3, max_length=200)


class SwitchOffRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=200)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return f"{value.isoformat()}Z" if value else None


@router.get("")
async def list_payouts(
    response: Response,
    db: AsyncIOMotorDatabase = Depends(get_database),
    admin: UserInDB = Depends(get_current_admin_user),
):
    """Everyone who submitted details, waiting requests first (oldest first)."""
    response.headers["Cache-Control"] = "no-store"
    rows = await db.payout_accounts.find({}).sort("updated_at", -1).to_list(500)
    users = UserRepository(db)
    items = []
    for row in rows:
        user = await users.get_by_id(row["user_id"]) if ObjectId.is_valid(row["user_id"]) else None
        request: Dict[str, Any] = row.get("request") or {}
        items.append({
            "user_id": row["user_id"],
            "email": user.email if user else None,
            "business_name": business_name(user) if user else None,
            "status": payouts.vendor_status(row),
            "off_reason": row.get("off_reason"),
            "account": {
                "active": payouts.is_active(row),
                "subaccount_code": row["subaccount_code"],
                "mode": row.get("mode"),
                "bank_name": row.get("bank_name"),
                "account_last4": row.get("account_last4"),
                "account_name": row.get("account_name"),
                "checked_with_paystack": row.get("checked_with_paystack"),
                "approved_at": _iso(row.get("approved_at")),
            } if row.get("subaccount_code") else None,
            "request": {
                **{k: request.get(k) for k in (
                    "id", "status", "reason", "bank_name", "account_number", "account_name", "name_checked")},
                "submitted_at": _iso(request.get("submitted_at")),
            } if request else None,
        })
    waiting = [i for i in items if i["request"] and i["request"]["status"] == payouts.PENDING]
    waiting.sort(key=lambda i: i["request"]["submitted_at"])
    return {
        "mode": paystack_mode(settings.PAYSTACK_SECRET_KEY),
        "items": waiting + [i for i in items if i not in waiting],
    }


@router.post("/{user_id}/approve", dependencies=[Depends(require_payment_links)])
async def approve_payout(
    user_id: str,
    body: ApproveRequest,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database),
    admin: UserInDB = Depends(get_current_admin_user),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    user = await UserRepository(db).get_by_id(user_id) if ObjectId.is_valid(user_id) else None
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        before = await payouts.approve(
            db, paystack, user_id, body.request_id, body.subaccount_code.strip(),
            confirmed=body.confirmed, approved_by=admin.id,
        )
    except payouts.ApprovalError as exc:
        return JSONResponse(
            status_code=409, headers={"Cache-Control": "no-store"},
            content={"detail": str(exc), "code": exc.code, "details": exc.details},
        )
    if not before.get("subaccount_code"):
        await log_product_event(db, PAYOUTS_CONNECTED, user_id)
    background_tasks.add_task(payouts.email_approved, user, before["request"])
    return {"status": payouts.ACTIVE}


@router.post("/{user_id}/needs-fixing", status_code=204)
async def needs_fixing(
    user_id: str, body: NeedsFixingRequest,
    db: AsyncIOMotorDatabase = Depends(get_database), admin: UserInDB = Depends(get_current_admin_user),
):
    """The user sees the reason in Settings. An account already in use stays in use."""
    if not await payouts.mark_needs_fixing(db, user_id, body.request_id, body.reason.strip()):
        raise HTTPException(status_code=409, detail="These details were changed or already approved. Reload the page.")


@router.post("/{user_id}/off", status_code=204)
async def switch_off(
    user_id: str, body: SwitchOffRequest,
    db: AsyncIOMotorDatabase = Depends(get_database), admin: UserInDB = Depends(get_current_admin_user),
):
    if not await payouts.switch_off(db, user_id, (body.reason or "").strip() or None):
        raise HTTPException(status_code=404, detail="This user has no payout account")
