"""
Payout accounts: the vendor submits bank details, an admin attaches a Paystack subaccount.

One ``payout_accounts`` document per user:

- The top level is the account in use: ``active``, ``subaccount_code``, ``mode`` (test / live), bank,
  last 4 digits. ``codes`` lists every code the user ever had; its unique index keeps a code from
  ever belonging to two users.
- ``request`` is the submission waiting for the admin. It holds the full account number, which is
  needed to create the subaccount by hand, until ``approve`` removes it in the same atomic update
  that switches the account over. So the old account stays in use until the new one is approved.

``active_payout_account`` is the only way to get a subaccount for a payment. It never returns one
from the other Paystack mode. Never log or email a full account number.
"""
import asyncio
import logging
import re
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.repositories.user_repository import UserInDB
from app.services.email import email_service
from app.services.paystack import PaystackClient, PaystackError, paystack_mode

logger = logging.getLogger(__name__)
logging.getLogger("pymongo").setLevel(logging.INFO)  # at DEBUG it logs whole documents, account numbers included

NOT_SET_UP, PENDING, ACTIVE, NEEDS_FIXING = "not_set_up", "pending", "active", "needs_fixing"
SUBACCOUNT_CODE = re.compile(r"^ACCT_[A-Za-z0-9]+$")


class ApprovalError(Exception):
    """An approval that was refused. ``details`` may hold the full bank details: for the admin only, never logged.

    ``code`` is ``needs_confirmation`` when Paystack couldn't be asked and the admin may confirm by hand.
    """

    def __init__(self, message: str, code: str = "refused", details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.details = details


def is_active(account: Optional[Dict[str, Any]]) -> bool:
    return bool(
        account and account.get("active") and account.get("subaccount_code")
        and account.get("mode") == paystack_mode(settings.PAYSTACK_SECRET_KEY)
    )


async def active_payout_account(db: AsyncIOMotorDatabase, user_id: str) -> Optional[Dict[str, Any]]:
    account = await db.payout_accounts.find_one({"user_id": user_id})
    return account if is_active(account) else None


def vendor_status(account: Optional[Dict[str, Any]]) -> str:
    if is_active(account):
        return ACTIVE
    account = account or {}
    if account.get("request"):
        return account["request"]["status"]
    return NEEDS_FIXING if account.get("off_reason") else NOT_SET_UP


async def submit_request(
    db: AsyncIOMotorDatabase, user_id: str, *, bank: Dict[str, Any], account_number: str, account_name: str,
    name_checked: bool,
) -> Dict[str, Any]:
    """Save bank details for approval, replacing an earlier submission. The account in use is not touched."""
    now = datetime.utcnow()
    request = {
        "id": uuid.uuid4().hex, "status": PENDING, "reason": None, "submitted_at": now,
        "bank_code": bank["code"], "bank_name": bank["name"], "bank_id": bank.get("id"),
        "account_number": account_number, "account_last4": account_number[-4:],
        "account_name": account_name, "name_checked": name_checked,
    }
    await db.payout_accounts.update_one(
        {"user_id": user_id},
        {
            "$set": {"request": request, "updated_at": now},
            "$unset": {"off_reason": ""},
            "$setOnInsert": {"active": False, "created_at": now},
        },
        upsert=True,
    )
    logger.info("Payout details submitted: user %s, request %s", user_id, request["id"])
    return request


def _same(a: Any, b: Any) -> bool:
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


async def _check_subaccount(paystack: PaystackClient, code: str, request: Dict[str, Any], confirmed: bool) -> bool:
    """True when Paystack's own copy matches the request, False when the admin confirmed by hand.
    Raises ApprovalError otherwise."""
    submitted = {k: request[k] for k in ("bank_name", "account_number", "account_name")}
    try:
        sub = await paystack.fetch_subaccount(code)
    except PaystackError as exc:
        if exc.status_code in (400, 404, 422):
            raise ApprovalError(f"Paystack has no subaccount {code} in {paystack_mode(settings.PAYSTACK_SECRET_KEY)} mode.")
        sub, problem = {}, str(exc)
    else:
        problem = "Paystack's answer is missing the bank details"

    found = {
        "bank_name": sub.get("settlement_bank"), "account_number": sub.get("account_number"),
        "account_name": sub.get("account_name"),
    }
    details = {"submitted": submitted, "paystack": found, "problem": None}
    if sub.get("subaccount_code") and sub["subaccount_code"] != code:
        raise ApprovalError("Paystack answered with a different subaccount.", "mismatch", details)
    mode = paystack_mode(settings.PAYSTACK_SECRET_KEY)
    if sub.get("domain") and sub["domain"] != mode:
        raise ApprovalError(f"This is a {sub['domain']} subaccount, but the server is in {mode} mode.", "mismatch", details)
    if sub.get("active") is False:
        raise ApprovalError("This subaccount is switched off in Paystack.", "mismatch", details)

    number = str(found["account_number"] or "").strip()
    readable = bool(re.fullmatch(r"\d{10}", number))
    bank_known = bool(sub.get("bank") or found["bank_name"])
    wrong = []
    if bank_known and not (
        (request.get("bank_id") is not None and str(sub.get("bank")) == str(request["bank_id"]))
        or _same(found["bank_name"], request["bank_name"])
    ):
        wrong.append("bank")
    if (readable and number != request["account_number"]) or (
        # A masked number can still show that it's the wrong one
        not readable and re.search(r"\d{4}$", number) and number[-4:] != request["account_last4"]
    ):
        wrong.append("account number")
    if wrong:
        raise ApprovalError(f"Paystack has a different {' and '.join(wrong)} from what the user submitted.", "mismatch", details)
    if readable and bank_known and sub.get("domain"):
        return True
    if confirmed:
        return False
    raise ApprovalError(
        "Paystack couldn't confirm this subaccount. Compare both sets of details yourself, then confirm.",
        "needs_confirmation", {**details, "problem": problem},
    )


async def approve(
    db: AsyncIOMotorDatabase, paystack: PaystackClient, user_id: str, request_id: str, code: str, *,
    confirmed: bool = False, approved_by: str,
) -> Dict[str, Any]:
    """Check ``code`` with Paystack and make it the user's account. Returns the document as it was before."""
    account = await db.payout_accounts.find_one({"user_id": user_id, "request.id": request_id})
    if not account:
        raise ApprovalError("These details were changed or already approved. Reload the page.")
    if not SUBACCOUNT_CODE.match(code):
        raise ApprovalError("A subaccount code looks like ACCT_xxxxxxxx.")
    taken = "This code already belongs to another user."
    if await db.payout_accounts.find_one({"codes": code, "user_id": {"$ne": user_id}}, {"_id": 1}):
        raise ApprovalError(taken)

    request = account["request"]
    checked = await _check_subaccount(paystack, code, request, confirmed)
    now = datetime.utcnow()
    try:
        before = await db.payout_accounts.find_one_and_update(
            {"user_id": user_id, "request.id": request_id},  # nothing changes if they submitted again meanwhile
            {
                "$set": {
                    "active": True, "subaccount_code": code, "mode": paystack_mode(settings.PAYSTACK_SECRET_KEY),
                    "bank_code": request["bank_code"], "bank_name": request["bank_name"],
                    "account_last4": request["account_last4"], "account_name": request["account_name"],
                    "checked_with_paystack": checked, "approved_by": approved_by, "approved_at": now, "updated_at": now,
                },
                "$addToSet": {"codes": code},
                "$unset": {"request": "", "off_reason": ""},
            },
            return_document=ReturnDocument.BEFORE,
        )
    except DuplicateKeyError:
        raise ApprovalError(taken) from None
    if not before:
        raise ApprovalError("These details were changed or already approved. Reload the page.")
    logger.info("Payout account approved: user %s, subaccount %s, by %s, checked with Paystack: %s",
                user_id, code, approved_by, checked)
    return before


async def mark_needs_fixing(db: AsyncIOMotorDatabase, user_id: str, request_id: str, reason: str) -> bool:
    result = await db.payout_accounts.update_one(
        {"user_id": user_id, "request.id": request_id},
        {"$set": {"request.status": NEEDS_FIXING, "request.reason": reason, "updated_at": datetime.utcnow()}},
    )
    return result.matched_count == 1


async def switch_off(db: AsyncIOMotorDatabase, user_id: str, reason: Optional[str] = None) -> bool:
    """Stop payments now. A waiting request stays, so it can still be approved."""
    result = await db.payout_accounts.update_one(
        {"user_id": user_id}, {"$set": {"active": False, "off_reason": reason, "updated_at": datetime.utcnow()}}
    )
    return result.matched_count == 1


# --- emails (background tasks; a mail failure never undoes a saved change) -----------------------

def _settings_url() -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/dashboard/settings?tab=get-paid"


async def email_submitted(user: UserInDB, business: str, request: Dict[str, Any], is_change: bool) -> None:
    """Tell the account owner and the InvoyQ team. Two sends, so one failing doesn't stop the other."""
    bank = {"bank_name": request["bank_name"], "last4": request["account_last4"]}
    for send, to, extra in (
        (email_service.send_payout_details_submitted, user.email, {"is_change": is_change, "url": _settings_url()}),
        (email_service.send_payout_request_alert, settings.PAYOUT_ALERT_EMAIL, {
            "is_change": is_change, "user_email": user.email, "business_name": business,
            "url": f"{settings.FRONTEND_URL.rstrip('/')}/admin/payouts",
        }),
    ):
        try:
            await asyncio.to_thread(send, to, **bank, **extra)
        except Exception as exc:
            logger.error("Payout email for user %s failed (%s)", user.id, type(exc).__name__)


async def email_approved(user: UserInDB, request: Dict[str, Any]) -> None:
    try:
        await asyncio.to_thread(
            email_service.send_payout_account_changed, user.email, bank_name=request["bank_name"],
            account_name=request["account_name"], last4=request["account_last4"], url=_settings_url(),
        )
    except Exception as exc:
        logger.error("Payout approval email for user %s failed (%s)", user.id, type(exc).__name__)
