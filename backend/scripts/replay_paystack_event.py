"""
Sign a Paystack event JSON file with the configured TEST secret and POST it to a webhook URL.

Used to simulate renewals and failed renewals against a local or staging server:

    cd backend
    python -m scripts.replay_paystack_event events/charge_success.json \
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("event_file", type=Path, help="JSON file with {event, data}")
    parser.add_argument("webhook_url", help="e.g. http://localhost:8000/v1/payments/webhook/paystack")
    args = parser.parse_args(argv)

    secret = settings.PAYSTACK_SECRET_KEY or ""
    if not secret.startswith("sk_test_"):
        print("Refusing: PAYSTACK_SECRET_KEY is not a Paystack test key (sk_test_).", file=sys.stderr)
        return 2

    body = args.event_file.read_bytes()
    try:
        json.loads(body)
    except ValueError:
        print("Refusing: event file is not valid JSON.", file=sys.stderr)
        return 2

    try:
        resp = httpx.post(
            args.webhook_url,
            content=body,
            headers={"Content-Type": "application/json", "x-paystack-signature": sign(body, secret)},
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        print(f"Request failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(resp.status_code)
    return 0 if resp.status_code < 300 else 1


if __name__ == "__main__":
    sys.exit(main())
