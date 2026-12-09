"""Expo Push Service sender (https://docs.expo.dev/push-notifications/sending-notifications/)."""

from dataclasses import dataclass, field

import httpx

from app.core.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
BATCH_SIZE = 100  # Expo accepts at most 100 messages per request


@dataclass
class PushResult:
    delivered: int = 0  # tickets Expo answered "ok"
    dead_tokens: list[str] = field(default_factory=list)  # DeviceNotRegistered: delete these
    errors: int = 0  # other ticket errors (logged by code)


class PushService:
    def __init__(self, access_token: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.access_token = access_token
        self.transport = transport  # tests pass an httpx.MockTransport

    async def send(self, tokens: list[str], title: str, body: str, data: dict) -> PushResult:
        """Send one notification to each token. Counts the "ok" tickets and collects the tokens Expo
        reports as DeviceNotRegistered (the caller deletes them). Other ticket errors are logged by
        error code only, never with the token. Raises on HTTP/network errors."""
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"

        result = PushResult()
        async with httpx.AsyncClient(transport=self.transport, timeout=15) as client:
            for start in range(0, len(tokens), BATCH_SIZE):
                batch = tokens[start : start + BATCH_SIZE]
                messages = [
                    {"to": t, "title": title, "body": body, "data": data, "sound": "default"} for t in batch
                ]
                response = await client.post(EXPO_PUSH_URL, json=messages, headers=headers)
                response.raise_for_status()
                tickets = response.json().get("data") or []
                for token, ticket in zip(batch, tickets):
                    if ticket.get("status") == "ok":
                        result.delivered += 1
                        continue
                    error = (ticket.get("details") or {}).get("error") or "unknown"
                    if error == "DeviceNotRegistered":
                        result.dead_tokens.append(token)
                    else:
                        result.errors += 1
                        logger.warning("Expo push ticket error: %s", error)
        return result


async def send_push(tokens: list[str], title: str, body: str, data: dict) -> PushResult:
    """Default push sender used by the growth job."""
    return await PushService(access_token=settings.EXPO_ACCESS_TOKEN).send(tokens, title, body, data)
