"""Rules for an invoice's status: who can move it where, when it becomes overdue, and what that does to stock.

Two fields mark invoices saved since these rules shipped. Older invoices don't have them, so they keep
the status and stock they had:

- ``sent_at``: set when an invoice becomes Sent. Only invoices with it turn Overdue by themselves.
- ``stock_held``: whether the invoice's products are out of stock because of it. ``stock_taken`` lists
  exactly what was taken, so that is what goes back.
"""
from datetime import datetime, time
from decimal import Decimal
from typing import Any, Dict, Optional

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument

from app.repositories.invoice_repository import InvoiceRepository, lagos_today, status_event
from app.repositories.product_repository import ProductRepository
from app.schemas.invoice_mongo import InvoiceInDB
from app.utils.logger import get_logger

logger = get_logger(__name__)

SHARE, UNDO_SHARE, MARK_PAID, MARK_UNPAID, CANCEL, REOPEN = (
    "share", "undo_share", "mark_paid", "mark_unpaid", "cancel", "reopen"
)
# Statuses that take products out of stock
HOLDS_STOCK = ("sent", "overdue", "paid")
NO_ONLINE_PAYMENT = {"amount_paid_kobo": {"$in": [None, 0]}}


class StatusError(Exception):
    """A change that isn't allowed; the message is shown to the user."""


class InvoiceStatusService:
    def __init__(self, db: AsyncIOMotorDatabase):
        self.db = db
        self.invoices = InvoiceRepository(db)

    async def refresh_overdue(self, user_id: str) -> None:
        """Sent becomes Overdue the day after the due date (Lagos). Run before a user's invoices are read."""
        now = datetime.utcnow()
        await self.db.invoices.update_many(
            {
                "user_id": user_id,
                "status": "sent",
                "sent_at": {"$ne": None},
                "due_date": {"$lt": datetime.combine(lagos_today(), time.min)},  # no due date never matches
            },
            {"$set": {"status": "overdue", "updated_at": now}, "$push": {"events": status_event("sent", "overdue", "due_date")}},
        )

    async def change(self, user_id: str, invoice_id: str, action: str) -> Optional[InvoiceInDB]:
        """Apply ``action`` and return the invoice, or None if it isn't the user's. Raises ``StatusError``."""
        await self.refresh_overdue(user_id)
        invoice = await self.invoices.get_by_id_and_user(invoice_id, user_id)
        if not invoice:
            return None
        await getattr(self, f"_{action}")(invoice)
        await self.sync_stock(invoice_id)
        await self.refresh_overdue(user_id)  # a draft can be shared after its due date
        return await self.invoices.get_by_id_and_user(invoice_id, user_id)

    # --- actions -----------------------------------------------------------------

    async def _share(self, invoice: InvoiceInDB) -> None:
        if invoice.status == "cancelled":
            raise StatusError("This invoice is cancelled. Reopen it before you share it.")
        if invoice.status == "draft":
            await self._move(invoice, "sent", SHARE, sent_at=datetime.utcnow())

    async def _undo_share(self, invoice: InvoiceInDB) -> None:
        if invoice.status == "draft":
            return
        if invoice.status not in ("sent", "overdue"):
            raise StatusError("Only a sent invoice can go back to draft.")
        started = await self.db.invoice_payments.find_one(
            {"invoice_id": invoice.id, "status": {"$ne": "failed"}}, {"_id": 1}
        )
        if started or invoice.amount_paid_kobo:
            raise StatusError("Your client has already started paying this invoice, so it can't go back to draft.")
        await self._move(invoice, "draft", UNDO_SHARE, guard=NO_ONLINE_PAYMENT, sent_at=None)

    async def _mark_paid(self, invoice: InvoiceInDB) -> None:
        if invoice.status == "cancelled":
            raise StatusError("This invoice is cancelled. Reopen it before you mark it as paid.")
        if invoice.status != "paid":
            await self._move(invoice, "paid", MARK_PAID, paid_at=datetime.utcnow())

    async def _mark_unpaid(self, invoice: InvoiceInDB) -> None:
        if invoice.status != "paid":
            raise StatusError("This invoice isn't marked as paid.")
        if invoice.amount_paid_kobo and invoice.amount_paid >= invoice.total:
            raise StatusError("Your client paid this invoice online, so it stays paid.")
        await self._move(invoice, self._previous(invoice), MARK_UNPAID, paid_at=None)

    async def _cancel(self, invoice: InvoiceInDB) -> None:
        if invoice.status == "cancelled":
            return
        if invoice.amount_paid_kobo:
            raise StatusError("Your client has already paid online, so this invoice can't be cancelled.")
        if invoice.status == "paid":
            raise StatusError("This invoice is paid. Mark it as not paid before you cancel it.")
        await self._move(invoice, "cancelled", CANCEL, guard=NO_ONLINE_PAYMENT)

    async def _reopen(self, invoice: InvoiceInDB) -> None:
        if invoice.status != "cancelled":
            raise StatusError("This invoice isn't cancelled.")
        await self._move(invoice, self._previous(invoice), REOPEN)

    @staticmethod
    def _previous(invoice: InvoiceInDB) -> str:
        """The unpaid status to return to: what it was before, or Draft when it was created this way."""
        for event in reversed(invoice.events):
            if event.action == "status_changed" and event.details.get("new_status") == invoice.status:
                old = event.details.get("old_status")
                if old in ("sent", "overdue"):
                    return "sent" if invoice.sent_at else old  # refresh_overdue decides for these
                break
        return "sent" if invoice.amount_paid_kobo else "draft"

    async def _move(
        self, invoice: InvoiceInDB, to: str, action: str, guard: Optional[Dict[str, Any]] = None, **fields: Any
    ) -> None:
        """One atomic update that only matches the status the decision was made on."""
        moved = await self.db.invoices.update_one(
            {"_id": ObjectId(invoice.id), "status": invoice.status, **(guard or {})},
            {
                "$set": {"status": to, "updated_at": datetime.utcnow(), **fields},
                "$push": {"events": status_event(invoice.status, to, action)},
            },
        )
        if not moved.modified_count:
            raise StatusError("This invoice has just changed. Refresh it and try again.")

    # --- stock -------------------------------------------------------------------

    async def sync_stock(self, invoice_id: str) -> None:
        """Take or return the invoice's products to match its status. Safe to call any number of times."""
        _id = ObjectId(invoice_id)
        products = ProductRepository(self.db)
        taken = await self.db.invoices.find_one_and_update(
            {"_id": _id, "stock_held": False, "status": {"$in": HOLDS_STOCK}},
            {"$set": {"stock_held": True, "stock_taken": []}},
        )
        if taken:
            for item in taken.get("items") or []:
                quantity = int(Decimal(str(item.get("quantity") or 0)))
                if not item.get("product_id") or quantity <= 0:
                    continue
                if not await self._adjust(products, taken["user_id"], item["product_id"], -quantity):
                    continue
                kept = await self.db.invoices.update_one(
                    {"_id": _id, "stock_held": True},
                    {"$push": {"stock_taken": {"product_id": item["product_id"], "quantity": quantity}}},
                )
                if not kept.modified_count:  # undone, or deleted, while we were taking it
                    await self._adjust(products, taken["user_id"], item["product_id"], quantity)
            return
        returned = await self.db.invoices.find_one_and_update(
            {"_id": _id, "stock_held": True, "status": {"$nin": HOLDS_STOCK}},
            {"$set": {"stock_held": False, "stock_taken": []}},
            return_document=ReturnDocument.BEFORE,
        )
        for item in (returned or {}).get("stock_taken") or []:
            await self._adjust(products, returned["user_id"], item["product_id"], item["quantity"])

    @staticmethod
    async def _adjust(products: ProductRepository, user_id: str, product_id: str, quantity: int) -> bool:
        """Too little stock never blocks an invoice, as before: it is logged and nothing is taken."""
        try:
            return bool(await products.adjust_quantity(product_id=product_id, user_id=user_id, adjustment=quantity))
        except Exception as exc:
            logger.warning("Stock of product %s not changed by %s: %s", product_id, quantity, exc)
            return False
