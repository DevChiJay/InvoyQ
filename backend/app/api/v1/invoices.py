from typing import List, Literal, Optional
from decimal import Decimal, ROUND_HALF_UP
from datetime import date
import datetime as dt
from fastapi import APIRouter, Depends, Header, HTTPException, status, Response, Query
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from app.dependencies.auth import get_current_user
from app.db.mongo import get_database, mongodb
from app.repositories.user_repository import UserInDB
from app.repositories.client_repository import ClientRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice_mongo import (
    InvoiceCreate, InvoiceInDB, InvoiceOut, InvoiceUpdate, UserBusinessInfo,
    InvoiceStatsResponse, InvoiceListResponse
)
from app.services.email import email_service
from app.services.invoice_payments import InvoicePaymentService, qr_data_uri
from app.services.invoice_status import SHARE, UNDO_SHARE, InvoiceStatusService, StatusError
from app.services.plans import INVOICES, UsageService
from app.utils.platform import PLATFORM_HEADER, client_platform_for_limits
from app.utils.transactions import transaction_session
from app.core.rate_limiter import email_send_rate_limiter
from pydantic import BaseModel


router = APIRouter()

TWO_PLACES = Decimal("0.01")


def _create_user_business_info(user: UserInDB) -> UserBusinessInfo:
    """Create user business info from user document."""
    return UserBusinessInfo(
        full_name=user.full_name,
        email=user.email,
        phone=getattr(user, 'phone', None),
        company_name=getattr(user, 'company_name', None),
        company_logo_url=getattr(user, 'company_logo_url', None),
        company_address=getattr(user, 'company_address', None),
        tax_id=getattr(user, 'tax_id', None),
        website=getattr(user, 'website', None),
    )


async def _add_pay_link(db: AsyncIOMotorDatabase, invoice: InvoiceInDB, out: InvoiceOut) -> None:
    out.pay_url = await InvoicePaymentService(db).pay_url(invoice)
    out.pay_qr = qr_data_uri(out.pay_url) if out.pay_url else None


async def _invoice_out(db: AsyncIOMotorDatabase, user: UserInDB, invoice: InvoiceInDB) -> InvoiceOut:
    """Single-invoice response: business info, client and pay link included."""
    client = await ClientRepository(db).get_by_id_and_user(client_id=invoice.client_id, user_id=str(user.id))
    out = InvoiceOut(**invoice.model_dump())
    out.user_business_info = _create_user_business_info(user)
    out.client = client.model_dump() if client else None
    await _add_pay_link(db, invoice, out)
    return out


@router.get("/invoices", response_model=InvoiceListResponse)
async def list_invoices(
    limit: int = Query(50, ge=1, le=500),
    skip: int = Query(0, ge=0),
    status: Optional[str] = Query(None),
    client_id: Optional[str] = Query(None),
    due_from: Optional[date] = Query(None),
    due_to: Optional[date] = Query(None),
    search: Optional[str] = Query(None, description="Search by invoice number or client name"),
    sort_by: str = Query("created_at", description="Field to sort by"),
    sort_order: int = Query(-1, description="Sort order: 1=asc, -1=desc"),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user),
):
    """
    List invoices for the authenticated user.

    Supports filtering by status, client, and due date range.
    Supports search by invoice number or client name.
    Returns paginated results with metadata (total, has_more).
    """
    await InvoiceStatusService(db).refresh_overdue(str(current_user.id))
    repo = InvoiceRepository(db)
    client_repo = ClientRepository(db)

    # Resolve client-name part of search into client_ids before querying invoices
    # so the search filter is applied inside MongoDB (before the skip/limit)
    search_client_ids: Optional[List[str]] = None
    number_search: Optional[str] = None
    if search:
        number_search = search
        matching_clients = await client_repo.list_by_user(
            user_id=str(current_user.id),
            search=search,
            limit=500,
        )
        search_client_ids = [c.id for c in matching_clients]

    invoices = await repo.list_by_user(
        user_id=str(current_user.id),
        status=status,
        client_id=client_id,
        due_from=due_from,
        due_to=due_to,
        number_search=number_search,
        search_client_ids=search_client_ids,
        skip=skip,
        limit=limit,
        sort_by=sort_by,
        sort_order=sort_order
    )

    total = await repo.count_by_user(
        user_id=str(current_user.id),
        status=status,
        client_id=client_id,
        due_from=due_from,
        due_to=due_to,
        number_search=number_search,
        search_client_ids=search_client_ids,
    )

    # Attach user business info and client data to each invoice
    result = []
    for invoice in invoices:
        client = await client_repo.get_by_id_and_user(
            client_id=invoice.client_id,
            user_id=str(current_user.id)
        )
        invoice_out = InvoiceOut(**invoice.model_dump())
        invoice_out.user_business_info = _create_user_business_info(current_user)
        invoice_out.client = client.model_dump() if client else None
        result.append(invoice_out)

    return InvoiceListResponse(
        items=result,
        total=total,
        limit=limit,
        offset=skip,
        has_more=(skip + len(result)) < total,
    )


@router.get("/invoices/stats", response_model=InvoiceStatsResponse)
async def get_invoice_stats(
    date_from: Optional[date] = Query(None, description="Filter from this date"),
    date_to: Optional[date] = Query(None, description="Filter to this date"),
    currency: Optional[str] = Query(None, description="Filter by currency (default: aggregate all)"),
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user),
):
    """
    Get invoice statistics for the authenticated user.
    
    Returns aggregated statistics including:
    - Total revenue (paid invoices only) and what is still owed (sent and overdue)
    - Amount and count by status (paid, pending, draft, overdue, cancelled)
    - Optional filtering by date range and currency
    
    This endpoint is optimized for dashboard metrics and doesn't require
    fetching all invoices. Perfect for showing accurate business stats.
    
    Query parameters (optional, reserved for premium features):
    - date_from: Start date for filtering invoices by issued_date
    - date_to: End date for filtering invoices by issued_date
    - currency: Filter by specific currency code
    """
    await InvoiceStatusService(db).refresh_overdue(str(current_user.id))
    repo = InvoiceRepository(db)
    
    # Get aggregated stats
    stats = await repo.get_stats(
        user_id=str(current_user.id),
        date_from=date_from,
        date_to=date_to,
        currency=currency
    )
    
    return InvoiceStatsResponse(
        stats=stats,
        date_from=date_from,
        date_to=date_to
    )


@router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
async def create_invoice(
    payload: InvoiceCreate,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user),
    x_client_platform: Optional[str] = Header(None, alias=PLATFORM_HEADER),
    user_agent: Optional[str] = Header(None),
):
    """
    Create a new invoice.
    
    - Validates client ownership
    - Auto-generates invoice number if not provided
    - Supports both manual items and product-based items
    - Uses MongoDB transactions when available (requires replica set)
    """
    client_repo = ClientRepository(db)
    invoice_repo = InvoiceRepository(db)
    
    # Ensure client belongs to current user
    client = await client_repo.get_by_id_and_user(
        client_id=payload.client_id,
        user_id=str(current_user.id)
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    
    # Set default issued_date to today if not provided
    # This ensures consistency between numbering and storage
    if not payload.issued_date:
        payload.issued_date = dt.date.today()
    
    # Count one invoice against the plan; it is given back if the invoice can't be created.
    usage = UsageService(db)
    ticket = await usage.consume(current_user, INVOICES, platform=client_platform_for_limits(x_client_platform, user_agent))

    try:
        # Retry logic for handling race conditions (max 3 attempts)
        max_retries = 3
        use_transactions = True  # Try transactions first
    
        for attempt in range(max_retries):
            try:
                # Generate invoice number if not provided
                number = payload.number
                if not number:
                    # Use the payload's issued_date (not server's today) for counting
                    # This ensures the count matches the date stored in the invoice
                    count_today = await invoice_repo.count_by_user_and_date(
                        user_id=str(current_user.id),
                        issued_date=payload.issued_date
                    )
                    number = f"INV-{payload.issued_date:%Y%m%d}-{count_today + 1:03d}"
            
                # Check for existing invoice with same number
                existing_invoice = await invoice_repo.get_by_number(
                    user_id=str(current_user.id),
                    number=number
                )
                if existing_invoice:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Invoice number '{number}' already exists. Please use a different number."
                    )
            
                # Create invoice with auto-generated number
                payload.number = number
            
                # Try to use transaction if available, otherwise use regular insert
                session = None
                if use_transactions:
                    try:
                        async with transaction_session(mongodb.client) as session:
                            invoice = await invoice_repo.create_invoice(
                                user_id=str(current_user.id),
                                client_id=payload.client_id,
                                invoice_data=payload,
                                session=session
                            )
                    except Exception as tx_error:
                        # Check if error is about transactions not being supported
                        error_msg = str(tx_error)
                        if "Transaction numbers" in error_msg or "replica set" in error_msg:
                            # Transactions not supported, fall back to non-transactional mode
                            print(f"⚠️  MongoDB transactions not available: {error_msg}")
                            print("   Falling back to non-transactional mode")
                            use_transactions = False
                            # Create without transaction
                            invoice = await invoice_repo.create_invoice(
                                user_id=str(current_user.id),
                                client_id=payload.client_id,
                                invoice_data=payload
                            )
                        else:
                            # Other transaction error, re-raise
                            raise
                else:
                    # Non-transactional mode
                    invoice = await invoice_repo.create_invoice(
                        user_id=str(current_user.id),
                        client_id=payload.client_id,
                        invoice_data=payload
                    )
            
                # Creation succeeded, break out of retry loop
                break
            
            except DuplicateKeyError as e:
                # Race condition: another request created the same invoice number
                # Retry with incremented count
                if attempt < max_retries - 1:
                    # Wait briefly before retrying (exponential backoff)
                    import asyncio
                    await asyncio.sleep(0.1 * (2 ** attempt))
                    continue
                else:
                    # Max retries exceeded
                    raise HTTPException(
                        status_code=500,
                        detail="Failed to create invoice due to concurrent requests. Please try again."
                    )
            except HTTPException:
                # Re-raise HTTP exceptions (like duplicate check above)
                raise
            except Exception as e:
                # Other errors should not retry
                raise
    except BaseException:
        await usage.refund(ticket)
        raise

    # A draft leaves stock alone; it is taken when the invoice is sent or paid
    await InvoiceStatusService(db).sync_stock(invoice.id)
    
    # Add user business info and client data
    invoice_out = InvoiceOut(**invoice.model_dump())
    invoice_out.user_business_info = _create_user_business_info(current_user)
    invoice_out.client = client.model_dump() if client else None
    await _add_pay_link(db, invoice, invoice_out)
    
    return invoice_out


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user)
):
    """
    Get a single invoice by ID.
    
    Returns 404 if invoice doesn't exist or doesn't belong to the user.
    """
    repo = InvoiceRepository(db)
    await InvoiceStatusService(db).refresh_overdue(str(current_user.id))
    
    invoice = await repo.get_by_id_and_user(
        invoice_id=invoice_id,
        user_id=str(current_user.id)
    )
    
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    return await _invoice_out(db, current_user, invoice)


@router.put("/invoices/{invoice_id}", response_model=InvoiceOut)
async def update_invoice(
    invoice_id: str,
    payload: InvoiceUpdate,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user)
):
    """
    Update an existing invoice.
    
    Only fields provided in the request will be updated.
    Returns 404 if invoice doesn't exist or doesn't belong to the user.
    """
    repo = InvoiceRepository(db)
    
    # Check if invoice exists and belongs to user
    existing_invoice = await repo.get_by_id_and_user(
        invoice_id=invoice_id,
        user_id=str(current_user.id)
    )
    
    if not existing_invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    # Update invoice
    invoice = await repo.update_invoice(
        invoice_id=invoice_id,
        user_id=str(current_user.id),
        invoice_data=payload
    )
    
    service = InvoiceStatusService(db)
    await service.sync_stock(invoice_id)
    await service.refresh_overdue(str(current_user.id))
    invoice = await repo.get_by_id_and_user(invoice_id=invoice_id, user_id=str(current_user.id)) or invoice
    
    return await _invoice_out(db, current_user, invoice)


class InvoiceStatusRequest(BaseModel):
    action: Literal["share", "undo_share", "mark_paid", "mark_unpaid", "cancel", "reopen"]


@router.post("/invoices/{invoice_id}/status", response_model=InvoiceOut)
async def change_invoice_status(
    invoice_id: str,
    request: InvoiceStatusRequest,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user)
):
    """
    Change an invoice's status by what the user did.

    `share` turns a draft into Sent and answers with its live `pay_url`; call it before the link or
    the PDF leaves the user's hands. 409 with a readable `detail` when the change isn't allowed.
    """
    try:
        invoice = await InvoiceStatusService(db).change(str(current_user.id), invoice_id, request.action)
    except StatusError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return await _invoice_out(db, current_user, invoice)


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invoice(
    invoice_id: str,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user)
):
    """
    Delete an invoice.
    
    Returns 404 if invoice doesn't exist or doesn't belong to the user.
    """
    repo = InvoiceRepository(db)
    
    deleted = await repo.delete_invoice(
        invoice_id=invoice_id,
        user_id=str(current_user.id)
    )
    
    if not deleted:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    return None


class SendInvoiceRequest(BaseModel):
    """Request body for sending invoice via email"""
    email: Optional[str] = None


@router.post("/invoices/{invoice_id}/send", dependencies=[Depends(email_send_rate_limiter.dependency())])
async def send_invoice_email(
    invoice_id: str,
    request: SendInvoiceRequest,
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user)
):
    """
    Send invoice via email to client.
    
    If email is not provided, uses the client's email from the invoice.
    A draft becomes Sent first, so the pay link in the email works; it goes back if the email fails.
    """
    repo = InvoiceRepository(db)
    client_repo = ClientRepository(db)
    
    # Get invoice
    invoice = await repo.get_by_id_and_user(
        invoice_id=invoice_id,
        user_id=str(current_user.id)
    )
    
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    # Get client to get email
    client = await client_repo.get_by_id_and_user(
        client_id=invoice.client_id,
        user_id=str(current_user.id)
    )
    
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    
    # Determine recipient email
    recipient_email = request.email or client.email
    
    if not recipient_email:
        raise HTTPException(
            status_code=400,
            detail="Client email not found. Please provide an email address."
        )
    
    was_draft = invoice.status == "draft"
    status_service = InvoiceStatusService(db)
    try:
        invoice = await status_service.change(str(current_user.id), invoice_id, SHARE) or invoice
    except StatusError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    
    pay_url = await InvoicePaymentService(db).pay_url(invoice)

    # Prepare invoice data for email/PDF
    invoice_data = {
        'number': invoice.number or "Draft",
        'issued_date': invoice.issued_date.strftime("%B %d, %Y") if invoice.issued_date else "",
        'due_date': invoice.due_date.strftime("%B %d, %Y") if invoice.due_date else "",
        'currency': invoice.currency,
        'subtotal': float(invoice.subtotal) if invoice.subtotal else 0,
        'discount': float(invoice.discount) if invoice.discount else 0,
        'tax': float(invoice.tax) if invoice.tax else 0,
        'total': float(invoice.total) if invoice.total else 0,
        'notes': invoice.notes or "",
        'payment_link': pay_url or invoice.payment_link or "",
        'pay_qr': qr_data_uri(pay_url) if pay_url else "",
        'amount_paid': float(invoice.amount_paid),
        'balance_due': float(invoice.balance_due),
        'items': [
            {
                'description': item.description,
                'quantity': float(item.quantity),
                'unit_price': float(item.unit_price),
                'amount': float(item.amount),
                'tax_rate': float(item.tax_rate) if item.tax_rate else 0
            }
            for item in invoice.items
        ]
    }
    
    # Prepare client data
    client_data = {
        'name': client.name,
        'email': client.email or "",
        'phone': client.phone or "",
        'address': client.address or ""
    }
    
    # Prepare user business info
    user_business_info = {
        'full_name': current_user.full_name or "",
        'email': current_user.email,
        'phone': getattr(current_user, 'phone', None) or "",
        'company_name': getattr(current_user, 'company_name', None) or "",
        'company_address': getattr(current_user, 'company_address', None) or "",
        'tax_id': getattr(current_user, 'tax_id', None) or "",
        'website': getattr(current_user, 'website', None) or ""
    }
    
    # Send email with detailed invoice and PDF attachment
    try:
        await email_service.send_invoice_with_details(
            to_email=recipient_email,
            invoice_data=invoice_data,
            client_data=client_data,
            user_business_info=user_business_info,
            attach_pdf=True
        )
    except Exception as e:
        if was_draft:
            try:
                await status_service.change(str(current_user.id), invoice_id, UNDO_SHARE)
            except StatusError:
                pass  # already being paid through a link shared another way
        raise HTTPException(
            status_code=500,
            detail=f"Failed to send email: {str(e)}"
        )
    
    return {"message": f"Invoice sent successfully to {recipient_email}"}
