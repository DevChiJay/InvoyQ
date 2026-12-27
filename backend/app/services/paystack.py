"""
Async Paystack API client and webhook signature check.

The secret key is only ever placed in the Authorization header of outgoing requests. It is
never logged, never included in exception messages and never shown in ``repr``. Errors are
raised as ``PaystackError`` built from the HTTP status and Paystack's ``message`` field only.
"""
import hashlib
import hmac
import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 15.0

# These log full request URLs, and the account-name lookup has the account number in its query string.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)


def paystack_mode(secret_key: Optional[str]) -> str:
    """"live" or "test", as in Paystack's ``domain`` field."""
    return "live" if (secret_key or "").startswith("sk_live_") else "test"


class PaystackError(Exception):
    """A failed Paystack call. The message never contains the key or request headers."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


def verify_signature(raw_body: bytes, header: Optional[str], secret: Optional[str]) -> bool:
    """True when ``header`` (``x-paystack-signature``) is the HMAC-SHA512 hex of the raw body.

    Missing secret or header is always False: an unconfigured server must not accept webhooks.
    """
    if not secret or not header:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body or b"", hashlib.sha512).hexdigest()
    # Compare bytes: compare_digest raises on non-ASCII str, and a bad header must just be False.
    return hmac.compare_digest(expected.encode("ascii"), header.strip().lower().encode("utf-8"))


class PaystackClient:
    def __init__(
        self,
        secret_key: str,
        base_url: Optional[str] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        if not secret_key:
            raise PaystackError("Paystack is not configured")
        self._secret_key = secret_key
        self.base_url = (base_url or settings.PAYSTACK_BASE_URL).rstrip("/")
        self._transport = transport

    def __repr__(self) -> str:
        return f"PaystackClient(base_url={self.base_url!r})"

    async def _request(self, method: str, path: str, json: Optional[Dict[str, Any]] = None,
                       params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._secret_key}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url, timeout=TIMEOUT_SECONDS, transport=self._transport
            ) as client:
                resp = await client.request(method, path, headers=headers, json=json, params=params)
        except httpx.HTTPError as exc:
            # Type name only: some httpx errors carry the request, which carries the header.
            logger.warning("Paystack %s %s failed: %s", method, path, type(exc).__name__)
            raise PaystackError(f"Paystack {path} request failed ({type(exc).__name__})") from None

        try:
            body = resp.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        message = str(body.get("message") or "")[:200]
        if resp.status_code >= 400 or body.get("status") is False:
            logger.warning("Paystack %s %s returned HTTP %s", method, path, resp.status_code)
            raise PaystackError(
                f"Paystack {path} failed: HTTP {resp.status_code}" + (f": {message}" if message else ""),
                status_code=resp.status_code,
            )
        return body

    async def initialize(
        self,
        email: str,
        plan_code: str,
        reference: str,
        callback_url: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, str]:
        """Start a checkout for ``plan_code``. The plan sets the real amount; ``amount`` is required anyway."""
        payload = {
            "email": email,
            "amount": settings.PRO_PRICE_NGN_KOBO,
            "currency": "NGN",
            "plan": plan_code,
            "reference": reference,
            "callback_url": callback_url,
            "metadata": metadata or {},
        }
        data = (await self._request("POST", "/transaction/initialize", payload)).get("data") or {}
        url = data.get("authorization_url")
        if not url:
            raise PaystackError("Paystack /transaction/initialize returned no authorization_url")
        return {"authorization_url": url, "reference": data.get("reference") or reference}

    async def initialize_invoice_payment(
        self,
        email: str,
        amount: int,
        reference: str,
        callback_url: str,
        subaccount: str,
        transaction_charge: int,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, str]:
        """Checkout that settles to ``subaccount``. ``transaction_charge`` is what the main account keeps;
        it is always sent, because without it Paystack applies the subaccount's percentage instead."""
        if not subaccount:
            raise PaystackError("An invoice payment needs a subaccount")
        payload = {
            "email": email,
            "amount": amount,
            "currency": "NGN",
            "reference": reference,
            "callback_url": callback_url,
            "subaccount": subaccount,
            "bearer": "subaccount",
            "transaction_charge": transaction_charge,
            "metadata": metadata or {},
        }
        data = (await self._request("POST", "/transaction/initialize", payload)).get("data") or {}
        url = data.get("authorization_url")
        if not url:
            raise PaystackError("Paystack /transaction/initialize returned no authorization_url")
        return {"authorization_url": url, "reference": data.get("reference") or reference}

    async def list_banks(self) -> List[Dict[str, Any]]:
        """Nigerian banks as ``{name, code, id}``, sorted by name, one per code. A subaccount names its bank by ``id``."""
        rows = (await self._request("GET", "/bank", params={"country": "nigeria", "currency": "NGN"})).get("data") or []
        banks = {r["code"]: (r["name"], r.get("id")) for r in rows if r.get("code") and r.get("name") and r.get("active", True)}
        if self._secret_key.startswith("sk_test_"):
            # Not in the list, but the only bank test mode resolves without a small daily limit
            banks["001"] = ("Test Bank (test mode only)", None)
        return [{"name": n, "code": c, "id": i} for c, (n, i) in sorted(banks.items(), key=lambda b: b[1][0].casefold())]

    async def resolve_account(self, account_number: str, bank_code: str) -> str:
        params = {"account_number": account_number, "bank_code": bank_code}
        data = (await self._request("GET", "/bank/resolve", params=params)).get("data") or {}
        name = str(data.get("account_name") or "").strip()
        if not name:
            raise PaystackError("Paystack /bank/resolve returned no account_name", 422)
        return name

    async def create_subaccount(self, business_name: str, settlement_bank: str, account_number: str) -> str:
        payload = {
            "business_name": business_name,
            "settlement_bank": settlement_bank,
            "account_number": account_number,
            # The main account's share when a payment names no transaction_charge. Ours always do.
            "percentage_charge": float(settings.PAYMENT_LINK_FEE_PERCENT),
        }
        data = (await self._request("POST", "/subaccount", payload)).get("data") or {}
        code = data.get("subaccount_code")
        if not code:
            raise PaystackError("Paystack /subaccount returned no subaccount_code")
        return code

    async def fetch_subaccount(self, code: str) -> Dict[str, Any]:
        """Includes the full ``account_number``: never log it."""
        return (await self._request("GET", f"/subaccount/{code}")).get("data") or {}

    async def verify(self, reference: str) -> Dict[str, Any]:
        """``data`` of ``GET /transaction/verify/:reference``."""
        return (await self._request("GET", f"/transaction/verify/{reference}")).get("data") or {}

    async def fetch_subscription(self, code: str) -> Dict[str, Any]:
        return (await self._request("GET", f"/subscription/{code}")).get("data") or {}

    async def disable_subscription(self, code: str, email_token: str) -> None:
        await self._request("POST", "/subscription/disable", {"code": code, "token": email_token})

    async def manage_link(self, code: str) -> str:
        """Paystack-hosted page where the customer updates their card or cancels."""
        data = (await self._request("GET", f"/subscription/{code}/manage/link")).get("data") or {}
        link = data.get("link")
        if not link:
            raise PaystackError("Paystack manage link missing in response")
        return link

    async def create_plan(self, name: str, amount: int, interval: str, currency: str) -> str:
        payload = {"name": name, "amount": amount, "interval": interval, "currency": currency}
        data = (await self._request("POST", "/plan", payload)).get("data") or {}
        code = data.get("plan_code")
        if not code:
            raise PaystackError("Paystack /plan returned no plan_code")
        return code
