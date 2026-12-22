"""
Apply a Paystack webhook event whose background processing failed, straight from the
``paystack_events_failed`` collection. No HTTP and no signing, so it works with test or live keys.

Dry run by default: prints only the event name, the key and the user id it would touch.

    cd backend
    python -m scripts.apply_failed_paystack_event charge.success:123456            # dry run
    python -m scripts.apply_failed_paystack_event charge.success:123456 --apply    # apply

With ``--apply`` it runs ``SubscriptionService(db).apply_event`` against MONGODB_URI /
MONGODB_DB_NAME (backend/.env) (an invoice payment, reference ``INVPAY-``, is verified with Paystack
and settled instead) and sets ``resolved_at`` on the failed row. Applying is
idempotent: the event goes through the usual ``paystack_events`` dedupe.
"""
import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402
from app.services.invoice_payments import SUCCESS, InvoicePaymentService, is_invoice_reference  # noqa: E402
from app.services.paystack import PaystackClient  # noqa: E402
from app.services.subscriptions import CHARGE_SUCCESS, SubscriptionService  # noqa: E402


async def run(db, key: str, apply: bool = False, paystack: Optional[PaystackClient] = None) -> Optional[Dict[str, Any]]:
    """``{event, key, user_id, applied}`` for the newest unresolved failed row, or None."""
    row = await db.paystack_events_failed.find_one(
        {"key": key, "resolved_at": None}, sort=[("created_at", -1)]
    )
    if not row or not row.get("event"):
        return None
    event = {"event": row["event"], "data": row.get("data") or {}}
    reference = event["data"].get("reference")
    if event["event"] == CHARGE_SUCCESS and is_invoice_reference(reference):
        return await _run_invoice_payment(db, row, key, reference, apply, paystack)
    service = SubscriptionService(db)
    user = await service._find_user(event["data"], use_metadata=row["event"] == CHARGE_SUCCESS)
    info = {"event": row["event"], "key": key, "user_id": user.id if user else None, "applied": False}
    if apply:
        await service.apply_event(event)
        await db.paystack_events_failed.update_one(
            {"_id": row["_id"]}, {"$set": {"resolved_at": datetime.utcnow()}}
        )
        info["applied"] = True
    return info


async def _run_invoice_payment(db, row, key, reference, apply, paystack) -> Dict[str, Any]:
    payment = await db.invoice_payments.find_one({"reference": reference}) or {}
    info = {"event": row["event"], "key": key, "user_id": payment.get("user_id"), "applied": False}
    if apply:
        service = InvoicePaymentService(db, paystack or PaystackClient(settings.PAYSTACK_SECRET_KEY))
        result = await service.settle(reference)
        await service.notify(reference)  # does nothing unless the payment was applied or didn't match
        if result != SUCCESS:
            raise RuntimeError("Paystack does not confirm this payment")
        await db.paystack_events_failed.update_one({"_id": row["_id"]}, {"$set": {"resolved_at": datetime.utcnow()}})
        info["applied"] = True
    return info


async def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("key", help="paystack_events_failed key, e.g. charge.success:123456")
    parser.add_argument("--apply", action="store_true", help="apply the event (default: dry run)")
    args = parser.parse_args(argv)

    from motor.motor_asyncio import AsyncIOMotorClient

    client = AsyncIOMotorClient(settings.MONGODB_URI, serverSelectionTimeoutMS=5000)
    try:
        try:
            info = await run(client[settings.MONGODB_DB_NAME], args.key, apply=args.apply)
        except Exception as exc:
            # Type only: exception text could carry payload values.
            print(f"Failed ({type(exc).__name__}); the row is left unresolved.", file=sys.stderr)
            return 1
    finally:
        client.close()

    if info is None:
        print("No unresolved failed event with that key.", file=sys.stderr)
        return 2
    mode = "applied" if info["applied"] else "dry run (add --apply)"
    print(f"{mode}: event={info['event']} key={info['key']} user_id={info['user_id'] or 'none found'}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
