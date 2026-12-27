"""
Public pay page API, mounted at ``/v1/pay``. No login: the random token in the link is the access.

Answers never include the vendor's or the client's contact details, notes, ids or the subaccount.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, EmailStr

from app.api.v1.payments import get_paystack_client, _paystack_failed
from app.core.config import settings
from app.core.rate_limiter import InMemoryRateLimiter
from app.db.mongo import get_database
from app.repositories.client_repository import ClientRepository
from app.repositories.user_repository import UserRepository
from app.schemas.invoice_mongo import InvoiceInDB
from app.services.invoice_payments import (
    LINK_OPENED, MISMATCH, SUCCESS, CheckoutError, InvoicePaymentService, business_name, is_payable, log_product_event,
)
from app.services.paystack import PaystackClient, PaystackError

router = APIRouter()

view_limiter = InMemoryRateLimiter(max_requests=60, window_minutes=1)
checkout_limiter = InMemoryRateLimiter(max_requests=10, window_minutes=1)


class CheckoutRequest(BaseModel):
    email: Optional[EmailStr] = None


def require_payment_links() -> None:
    if not settings.PAYMENT_LINKS_ENABLED:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Online payment is not available")


async def _invoice(token: str, db: AsyncIOMotorDatabase = Depends(get_database)) -> InvoiceInDB:
    invoice = await InvoicePaymentService(db).invoice_by_token(token)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice


async def _client_email(db: AsyncIOMotorDatabase, invoice: InvoiceInDB) -> Optional[str]:
    client = await ClientRepository(db).get_by_id_and_user(client_id=invoice.client_id, user_id=invoice.user_id)
    return (client.email or "").strip() or None if client else None


async def _summary(db: AsyncIOMotorDatabase, invoice: InvoiceInDB) -> Dict[str, Any]:
    vendor = await UserRepository(db).get_by_id(invoice.user_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Invoice not found")
    payable = (
        settings.PAYMENT_LINKS_ENABLED
        and is_payable(invoice)
        and bool(await InvoicePaymentService(db).active_account(invoice.user_id))
    )
    return {
        "business_name": business_name(vendor),
        "business_logo_url": vendor.company_logo_url,
        "number": invoice.number,
        "issued_date": invoice.issued_date.isoformat() if invoice.issued_date else None,
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "currency": invoice.currency,
        "items": [
            {"description": i.description, "quantity": str(i.quantity), "amount": str(i.amount)} for i in invoice.items
        ],
        "total": str(invoice.total),
        "amount_paid": str(invoice.amount_paid),
        "balance_due": str(invoice.balance_due),
        "payment_state": invoice.payment_state,
        "paid_at": f"{invoice.paid_at.isoformat()}Z" if invoice.paid_at else None,
        "cancelled": invoice.status == "cancelled",
        "payable": payable,
        "needs_email": payable and not await _client_email(db, invoice),
    }


@router.get("/{token}", dependencies=[Depends(view_limiter.dependency())])
async def get_pay_page(invoice: InvoiceInDB = Depends(_invoice), db: AsyncIOMotorDatabase = Depends(get_database)):
    return await _summary(db, invoice)


@router.post("/{token}/opened", status_code=204, dependencies=[Depends(view_limiter.dependency())])
async def pay_page_opened(invoice: InvoiceInDB = Depends(_invoice), db: AsyncIOMotorDatabase = Depends(get_database)):
    """Sent by the page's script, so link previews (WhatsApp, mail scanners) are not counted."""
    await log_product_event(db, LINK_OPENED, invoice.user_id, invoice.id)
    return Response(status_code=204)


@router.post("/{token}/checkout", dependencies=[Depends(checkout_limiter.dependency()), Depends(require_payment_links)])
async def start_checkout(
    body: CheckoutRequest,
    invoice: InvoiceInDB = Depends(_invoice),
    db: AsyncIOMotorDatabase = Depends(get_database),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    email = str(body.email).lower() if body.email else await _client_email(db, invoice)
    if not email:
        raise HTTPException(status_code=400, detail="Enter your email address so we can send your receipt")
    try:
        url = await InvoicePaymentService(db, paystack).start_checkout(invoice, email)
    except CheckoutError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except PaystackError as exc:
        raise _paystack_failed("invoice checkout", exc)
    return {"authorization_url": url}


@router.get("/{token}/status", dependencies=[Depends(view_limiter.dependency())])
async def payment_status(
    background_tasks: BackgroundTasks,
    reference: str = Query(..., max_length=100),
    invoice: InvoiceInDB = Depends(_invoice),
    db: AsyncIOMotorDatabase = Depends(get_database),
    paystack: PaystackClient = Depends(get_paystack_client),
):
    """After Paystack's redirect. Asks Paystack, so a late webhook doesn't leave the customer guessing."""
    if not await db.invoice_payments.find_one({"reference": reference, "invoice_id": invoice.id}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="Payment not found")
    service = InvoicePaymentService(db, paystack)
    try:
        result = await service.settle(reference)
    except PaystackError as exc:
        raise _paystack_failed("verify", exc)
    if result in (SUCCESS, MISMATCH):
        background_tasks.add_task(service.notify, reference)
    fresh = await service.invoice_by_token(invoice.pay_token)
    return {"result": result, "invoice": await _summary(db, fresh or invoice)}
