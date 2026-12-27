"""
Invoices that collect the money: pay links, Paystack checkout and applying a payment.

InvoyQ never holds a vendor's money. Every checkout names the vendor's own Paystack subaccount
(``payout_accounts``) with ``bearer: "subaccount"``, and ``transaction_charge`` is InvoyQ's whole
share: ``PAYMENT_LINK_FEE_PERCENT`` capped at ``PAYMENT_LINK_FEE_CAP_KOBO`` on Free, 0 on Pro. The 0
is sent explicitly: left out, Paystack falls back to the subaccount's ``percentage_charge``.
Without an active subaccount there is no checkout.

A payment is applied by ``settle(reference)`` from the webhook, the pay page's return and the
recovery script alike. It asks Paystack (never the webhook body), checks reference, amount,
currency and subaccount, then changes the invoice in one atomic update that only matches while the
reference isn't in ``payments`` yet, so any number of concurrent calls count once.

Money is integer kobo here; ``amount_paid_kobo`` on the invoice is an int, unlike the string totals.
Logs carry ids and references only.
"""
import asyncio
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Decimal
from typing import Any, Dict, Optional

import segno
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument

from app.core.config import settings
from app.repositories.invoice_repository import InvoiceRepository
from app.repositories.user_repository import UserInDB, UserRepository
from app.schemas.invoice_mongo import OWED_STATUSES, InvoiceInDB
from app.services.invoice_status import InvoiceStatusService
from app.services.email import email_service
from app.services.paystack import PaystackClient, PaystackError
from app.services.payouts import active_payout_account
from app.services.plans import is_pro_active
from app.services.subscriptions import parse_paystack_datetime

logger = logging.getLogger(__name__)

REFERENCE_PREFIX = "INVPAY-"  # Paystack allows only letters, digits, "-", "." and "=" in a reference
CURRENCY = "NGN"
MIN_KOBO = 10000  # NGN 100
CHECKOUT_REUSE_WINDOW = timedelta(minutes=30)

SUCCESS, PENDING, FAILED, MISMATCH = "success", "pending", "failed", "mismatch"
PENDING_STATUSES = {"ongoing", "pending", "processing", "queued", "abandoned", ""}  # "abandoned" = not finished yet

PAYOUTS_CONNECTED, LINK_OPENED, PAYMENT_SUCCEEDED = "payouts_connected", "pay_link_opened", "payment_succeeded"


def is_invoice_reference(reference: Any) -> bool:
    return isinstance(reference, str) and reference.startswith(REFERENCE_PREFIX)


def fee_kobo(amount_kobo: int, pro: bool) -> int:
    """InvoyQ's fee, rounded down to a whole kobo."""
    if pro:
        return 0
    fee = (Decimal(amount_kobo) * settings.PAYMENT_LINK_FEE_PERCENT / 100).to_integral_value(ROUND_DOWN)
    return min(int(fee), settings.PAYMENT_LINK_FEE_CAP_KOBO)


def balance_kobo(invoice: InvoiceInDB) -> int:
    return int((invoice.balance_due * 100).to_integral_value(ROUND_HALF_EVEN))


def is_payable(invoice: InvoiceInDB) -> bool:
    return (
        invoice.status in OWED_STATUSES
        and invoice.currency.upper() == CURRENCY
        and balance_kobo(invoice) >= MIN_KOBO
    )


def format_naira(kobo: int) -> str:
    return f"₦{Decimal(kobo) / 100:,.2f}"


def pay_url_for(token: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/pay/{token}"


def qr_data_uri(url: str) -> str:
    return segno.make(url, error="m", micro=False).png_data_uri(scale=6, border=2)


async def log_product_event(db: AsyncIOMotorDatabase, name: str, user_id: str, invoice_id: Optional[str] = None) -> None:
    """Product event for the stats endpoint: ids and time only."""
    await db.product_events.insert_one(
        {"name": name, "user_id": user_id, "invoice_id": invoice_id, "created_at": datetime.utcnow()}
    )


class CheckoutError(Exception):
    """A checkout that can't start; the message is shown to the customer."""

    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


class InvoicePaymentService:
    def __init__(self, db: AsyncIOMotorDatabase, paystack: Optional[PaystackClient] = None):
        self.db = db
        self.paystack = paystack
        self.invoices = InvoiceRepository(db)

    # --- links -----------------------------------------------------------------

    async def active_account(self, user_id: str) -> Optional[Dict[str, Any]]:
        return await active_payout_account(self.db, user_id)

    async def pay_url(self, invoice: InvoiceInDB) -> Optional[str]:
        """The invoice's public pay link (its token is made on first need), or None if it can't be paid online."""
        if not settings.PAYMENT_LINKS_ENABLED or not is_payable(invoice) or not await self.active_account(invoice.user_id):
            return None
        if invoice.pay_token:
            return pay_url_for(invoice.pay_token)
        _id = ObjectId(invoice.id)
        await self.db.invoices.update_one(
            {"_id": _id, "pay_token": None}, {"$set": {"pay_token": secrets.token_urlsafe(18)}}
        )
        doc = await self.db.invoices.find_one({"_id": _id}, {"pay_token": 1})  # a concurrent request may have won
        return pay_url_for(doc["pay_token"]) if doc and doc.get("pay_token") else None

    async def invoice_by_token(self, token: str) -> Optional[InvoiceInDB]:
        return await self.invoices.get_one({"pay_token": token}) if token else None

    # --- checkout ----------------------------------------------------------------

    async def start_checkout(self, invoice: InvoiceInDB, email: str) -> str:
        """Paystack checkout URL for the balance due. The amount always comes from the invoice."""
        account = await self.active_account(invoice.user_id)
        vendor = await UserRepository(self.db).get_by_id(invoice.user_id)
        if not account or not vendor or not is_payable(invoice):
            raise CheckoutError("This invoice can't be paid online right now. Please contact the business.")

        now = datetime.utcnow()
        amount = balance_kobo(invoice)
        fee = fee_kobo(amount, is_pro_active(vendor, now))
        recent = await self.db.invoice_payments.find_one(
            {
                "invoice_id": invoice.id,
                "status": "initialized",
                "created_at": {"$gte": now - CHECKOUT_REUSE_WINDOW},
                "authorization_url": {"$type": "string"},
            },
            sort=[("created_at", -1)],
        )
        if recent:
            # Already paid with the webhook still on its way? Don't open a second checkout.
            if await self.settle(recent["reference"]) == SUCCESS:
                raise CheckoutError("This payment has already gone through. Refresh the page to see it.")
            wanted = (amount, fee, account["subaccount_code"], email)
            if (recent["amount_kobo"], recent["fee_kobo"], recent["subaccount_code"], recent["customer_email"]) == wanted:
                return recent["authorization_url"]

        reference = f"{REFERENCE_PREFIX}{uuid.uuid4().hex}"
        await self.db.invoice_payments.insert_one({
            "reference": reference,
            "invoice_id": invoice.id,
            "invoice_number": invoice.number,
            "user_id": invoice.user_id,
            "amount_kobo": amount,
            "fee_kobo": fee,
            "currency": CURRENCY,
            "subaccount_code": account["subaccount_code"],
            "customer_email": email,
            "status": "initialized",
            "created_at": now,
            "notified_at": None,
            "seen_at": None,
        })
        try:
            result = await self.paystack.initialize_invoice_payment(
                email=email,
                amount=amount,
                reference=reference,
                callback_url=pay_url_for(invoice.pay_token),
                subaccount=account["subaccount_code"],
                transaction_charge=fee,
                metadata={"purpose": "invoice_payment", "invoice_id": invoice.id},
            )
        except PaystackError:
            await self.db.invoice_payments.update_one({"reference": reference}, {"$set": {"status": FAILED}})
            raise
        await self.db.invoice_payments.update_one(
            {"reference": reference}, {"$set": {"authorization_url": result["authorization_url"]}}
        )
        logger.info("Invoice checkout started: invoice %s, reference %s", invoice.id, reference)
        return result["authorization_url"]

    # --- applying a payment ---------------------------------------------------------

    async def settle(self, reference: str) -> Optional[str]:
        """Verify ``reference`` with Paystack and apply it. Safe to call any number of times.

        Returns success / pending / failed / mismatch, or None for a reference we never made.
        Raises ``PaystackError`` when Paystack can't be asked. Call ``notify`` after success or mismatch.
        """
        payment = await self.db.invoice_payments.find_one({"reference": reference})
        if not payment:
            logger.error("Invoice payment %s is not one of ours; ignored", reference)
            return None
        if payment["status"] == SUCCESS:
            return SUCCESS

        data = await self.paystack.verify(reference)
        status = str(data.get("status") or "").lower()
        if status in PENDING_STATUSES:
            return PENDING
        if status != "success":
            return FAILED  # the customer may still retry the same checkout, so the row stays open

        problem = self._problem(payment, data)
        if problem:
            logger.error("Invoice payment %s: %s does not match; invoice %s left unchanged",
                         reference, problem, payment["invoice_id"])
            await self.db.invoice_payments.update_one(
                {"reference": reference, "status": {"$ne": SUCCESS}},
                {"$set": {"status": MISMATCH, "mismatch": problem, "verified_at": datetime.utcnow()}},
            )
            return MISMATCH
        self._check_split(payment, data)

        paid_at = parse_paystack_datetime(data.get("paid_at") or data.get("paidAt")) or datetime.utcnow()
        extra = await self._apply(payment, paid_at)
        await InvoiceStatusService(self.db).sync_stock(payment["invoice_id"])
        claimed = await self.db.invoice_payments.find_one_and_update(
            {"reference": reference, "status": {"$ne": SUCCESS}},
            {"$set": {"status": SUCCESS, "paid_at": paid_at, "paystack_id": data.get("id"), **extra}},
        )
        if claimed:  # exactly one caller gets here
            await log_product_event(self.db, PAYMENT_SUCCEEDED, payment["user_id"], payment["invoice_id"])
            logger.info("Invoice payment applied: invoice %s, reference %s", payment["invoice_id"], reference)
        return SUCCESS

    @staticmethod
    def _problem(payment: Dict[str, Any], data: Dict[str, Any]) -> Optional[str]:
        """Name of the first field that isn't what we asked Paystack to charge."""
        if data.get("reference") != payment["reference"]:
            return "reference"
        try:
            if int(data.get("amount")) != payment["amount_kobo"]:
                return "amount"
        except (TypeError, ValueError):
            return "amount"
        if str(data.get("currency") or "").upper() != payment["currency"]:
            return "currency"
        subaccount = data.get("subaccount")
        code = subaccount.get("subaccount_code") if isinstance(subaccount, dict) else subaccount
        return None if code == payment["subaccount_code"] else "subaccount"

    @staticmethod
    def _check_split(payment: Dict[str, Any], data: Dict[str, Any]) -> None:
        """The customer has paid either way, so a wrong split is an alarm, not a reason to ignore the payment."""
        split = data.get("fees_split")
        kept = split.get("integration") if isinstance(split, dict) else None
        try:
            if kept is not None and int(kept) != payment["fee_kobo"]:
                logger.error("Invoice payment %s: InvoyQ's share is not the expected fee", payment["reference"])
        except (TypeError, ValueError):
            logger.error("Invoice payment %s: unreadable split", payment["reference"])

    async def _apply(self, payment: Dict[str, Any], paid_at: datetime) -> Dict[str, Any]:
        """One atomic update of the invoice; a no-op if this reference is already on it."""
        now = datetime.utcnow()
        amount = payment["amount_kobo"]
        entry = {"reference": payment["reference"], "amount_kobo": amount, "paid_at": paid_at}
        event = {
            "action": "payment_received",
            "timestamp": now,
            "details": {"amount": str(Decimal(amount) / 100), "reference": payment["reference"], "method": "paystack"},
        }
        total_kobo = {"$round": [{"$multiply": [
            {"$convert": {"input": "$total", "to": "decimal", "onError": None, "onNull": None}}, 100]}, 0]}
        before = await self.db.invoices.find_one_and_update(
            {"_id": ObjectId(payment["invoice_id"]), "payments.reference": {"$ne": payment["reference"]}},
            [
                {"$set": {
                    "payments": {"$concatArrays": [{"$ifNull": ["$payments", []]}, [{"$literal": entry}]]},
                    "events": {"$concatArrays": [{"$ifNull": ["$events", []]}, [{"$literal": event}]]},
                    "amount_paid_kobo": {"$add": [{"$ifNull": ["$amount_paid_kobo", 0]}, amount]},
                    "updated_at": now,
                    "_total": total_kobo,
                }},
                {"$set": {"_full": {"$or": [
                    {"$eq": ["$status", "paid"]},
                    {"$and": [{"$ne": ["$_total", None]}, {"$gte": ["$amount_paid_kobo", "$_total"]}]},
                ]}}},
                {"$set": {
                    "status": {"$switch": {
                        "branches": [
                            {"case": "$_full", "then": "paid"},
                            {"case": {"$eq": ["$status", "draft"]}, "then": "sent"},
                        ],
                        "default": "$status",
                    }},
                    # Taken back to draft while the customer was paying: it is sent after all
                    "sent_at": {"$cond": [{"$eq": ["$status", "draft"]}, now, "$sent_at"]},
                    "paid_at": {"$cond": ["$_full", {"$ifNull": ["$paid_at", paid_at]}, None]},
                }},
                {"$unset": ["_total", "_full"]},
            ],
            return_document=ReturnDocument.BEFORE,
        )
        if before:
            return {"extra": True} if before.get("status") == "paid" else {}
        if not await self.db.invoices.find_one({"_id": ObjectId(payment["invoice_id"])}, {"_id": 1}):
            logger.warning("Invoice payment %s: invoice %s was deleted", payment["reference"], payment["invoice_id"])
            return {"invoice_deleted": True}
        return {}

    # --- telling the vendor ------------------------------------------------------------

    async def notify(self, reference: str) -> None:
        """Once per payment: email the vendor when it was applied, or the InvoyQ team when it didn't match.
        The in-app notice needs nothing: it lists unseen successful payments."""
        payment = await self.db.invoice_payments.find_one_and_update(
            {"reference": reference, "status": {"$in": [SUCCESS, MISMATCH]}, "notified_at": None},
            {"$set": {"notified_at": datetime.utcnow()}},
        )
        if not payment:
            return
        try:
            if payment["status"] == MISMATCH:
                await asyncio.to_thread(
                    email_service.send_payment_mismatch, settings.PAYOUT_ALERT_EMAIL, reference=reference,
                    invoice_id=payment["invoice_id"], amount=format_naira(payment["amount_kobo"]),
                    problem=payment.get("mismatch") or "details",
                )
                return
            vendor = await UserRepository(self.db).get_by_id(payment["user_id"])
            if not vendor:
                return
            note = None
            balance = None
            if payment.get("invoice_deleted"):
                note = "This invoice was deleted before the payment came in. The money is still on its way to your bank."
            elif payment.get("extra"):
                note = "This invoice was already marked as paid, so your client may have paid twice. Please check with them."
            else:
                invoice = await self.invoices.get_by_id_and_user(payment["invoice_id"], payment["user_id"])
                if invoice and balance_kobo(invoice) > 0:
                    balance = format_naira(balance_kobo(invoice))
            await asyncio.to_thread(
                email_service.send_payment_received,
                vendor.email,
                invoice_number=payment["invoice_number"],
                amount=format_naira(payment["amount_kobo"]),
                balance=balance,
                note=note,
                url=None if payment.get("invoice_deleted")
                else f"{settings.FRONTEND_URL.rstrip('/')}/dashboard/invoices/{payment['invoice_id']}",
            )
        except Exception as exc:
            logger.error("Payment email for %s failed (%s)", reference, type(exc).__name__)


def business_name(user: UserInDB) -> str:
    return (user.company_name or "").strip() or (user.full_name or "").strip() or "InvoyQ business"
