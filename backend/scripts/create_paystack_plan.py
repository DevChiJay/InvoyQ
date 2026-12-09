"""
Create the InvoyQ Pro monthly plan on Paystack (₦15,000 / month).

Dry run by default: prints the request body that would be sent (never the key). Add --apply
to create the plan; it then prints only the new plan code, to put in PAYSTACK_PLAN_CODE_NGN.

    cd backend
    python -m scripts.create_paystack_plan --name "InvoyQ Pro (NGN)"           # dry run
    python -m scripts.create_paystack_plan --name "InvoyQ Pro (NGN)" --apply   # test key
    python -m scripts.create_paystack_plan --name "InvoyQ Pro (NGN)" --apply --live

Uses PAYSTACK_SECRET_KEY / PAYSTACK_BASE_URL from the environment (backend/.env). Refuses to
run with a key that is not sk_test_ unless --live is given.

Dashboard alternative: Paystack Dashboard -> Products -> Plans -> Create plan, with name
"InvoyQ Pro (NGN)", amount 15000 NGN, interval Monthly; copy its PLN_... code into
PAYSTACK_PLAN_CODE_NGN. Do this separately in test mode and live mode (codes differ).
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402
from app.services.paystack import PaystackClient, PaystackError  # noqa: E402

INTERVAL = "monthly"
CURRENCY = "NGN"


def build_body(name: str) -> dict:
    return {"name": name, "amount": settings.PRO_PRICE_NGN_KOBO, "interval": INTERVAL, "currency": CURRENCY}


async def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="InvoyQ Pro (NGN)", help="Plan name shown on Paystack")
    parser.add_argument("--apply", action="store_true", help="Create the plan (default is a dry run)")
    parser.add_argument("--live", action="store_true", help="Allow a non-test (sk_live_) key")
    args = parser.parse_args(argv)

    body = build_body(args.name)
    key = settings.PAYSTACK_SECRET_KEY
    if key and not key.startswith("sk_test_") and not args.live:
        print("Refusing: PAYSTACK_SECRET_KEY is not a test key (sk_test_). Add --live to use it.", file=sys.stderr)
        return 2

    if not args.apply:
        print("Dry run. Would POST /plan with:")
        print(json.dumps(body, indent=2))
        print("Add --apply to create it.")
        return 0

    if not key:
        print("PAYSTACK_SECRET_KEY is not set.", file=sys.stderr)
        return 2
    try:
        code = await PaystackClient(key, settings.PAYSTACK_BASE_URL).create_plan(**body)
    except PaystackError as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1
    print(code)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
