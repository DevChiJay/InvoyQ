"""
Sign a Paystack event JSON file with the configured TEST secret and POST it to a webhook URL.

Used to simulate renewals and failed renewals against a local or staging server:

    cd backend
    python -m scripts.replay_paystack_event events/charge_success.json \
        http://localhost:8000/v1/payments/webhook/paystack

Or replay an event whose background processing failed, by its key in the
``paystack_events_failed`` collection (MONGODB_URI / MONGODB_DB_NAME from the environment); the
row gets ``replayed_at`` on a 2xx answer:

    python -m scripts.replay_paystack_event --failed-key charge.success:123456 \
        http://localhost:8000/v1/payments/webhook/paystack

Reads PAYSTACK_SECRET_KEY from the environment (backend/.env). Refuses anything that is not an
``sk_test_`` key. The file's bytes are sent exactly as signed. Prints only the HTTP status.
"""
import argparse
import hashlib
import hmac
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha512).hexdigest()


def _load_failed(key: str):
    """(raw body, row id) of the newest not-yet-replayed failed event with ``key``."""
    from pymongo import MongoClient

    client = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=5000)
    try:
        row = client[settings.MONGODB_DB_NAME].paystack_events_failed.find_one(
            {"key": key, "replayed_at": None}, sort=[("created_at", -1)]
        )
    finally:
        client.close()
    if not row or not row.get("event"):
        return None, None
    return json.dumps({"event": row["event"], "data": row.get("data") or {}}).encode("utf-8"), row["_id"]


def _mark_replayed(row_id) -> None:
    from datetime import datetime

    from pymongo import MongoClient

    client = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=5000)
    try:
        client[settings.MONGODB_DB_NAME].paystack_events_failed.update_one(
            {"_id": row_id}, {"$set": {"replayed_at": datetime.utcnow()}}
        )
    finally:
        client.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--failed-key", help="replay this key from paystack_events_failed instead of a file")
    parser.add_argument("args", nargs="+", metavar="[event_file] webhook_url",
                        help="JSON file with {event, data} (omit with --failed-key), then the webhook URL")
    args = parser.parse_args(argv)
    expected = 1 if args.failed_key else 2
    if len(args.args) != expected:
        parser.error("give a webhook URL with --failed-key, or an event file and a webhook URL")
    webhook_url = args.args[-1]

    secret = settings.PAYSTACK_SECRET_KEY or ""
    if not secret.startswith("sk_test_"):
        print("Refusing: PAYSTACK_SECRET_KEY is not a Paystack test key (sk_test_).", file=sys.stderr)
        return 2

    row_id = None
    if args.failed_key:
        body, row_id = _load_failed(args.failed_key)
        if body is None:
            print("No unreplayed failed event with that key.", file=sys.stderr)
            return 2
    else:
        body = Path(args.args[0]).read_bytes()
        try:
            json.loads(body)
        except ValueError:
            print("Refusing: event file is not valid JSON.", file=sys.stderr)
            return 2

    try:
        resp = httpx.post(
            webhook_url,
            content=body,
            headers={"Content-Type": "application/json", "x-paystack-signature": sign(body, secret)},
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        print(f"Request failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(resp.status_code)
    if resp.status_code < 300 and row_id is not None:
        _mark_replayed(row_id)
    return 0 if resp.status_code < 300 else 1


if __name__ == "__main__":
    sys.exit(main())
