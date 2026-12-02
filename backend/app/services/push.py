"""Expo Push Service sender (https://docs.expo.dev/push-notifications/sending-notifications/)."""

import httpx

from app.core.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
BATCH_SIZE = 100  # Expo accepts at most 100 messages per request


class PushService:
    def __init__(self, access_token: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.access_token = access_token
        self.transport = transport  # tests pass an httpx.MockTransport

    async def send(self, tokens: list[str], title: str, body: str, data: dict) -> list[str]:
        """Send one notification to each token. Returns the tokens Expo reports as DeviceNotRegistered,
        which the caller should delete. Raises on HTTP/network errors."""
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"

        dead: list[str] = []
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
                    if ticket.get("status") != "error":
                        continue
                    error = (ticket.get("details") or {}).get("error")
                    if error == "DeviceNotRegistered":
                        dead.append(token)
                    else:
                        logger.warning("Expo push ticket error: %s", error or ticket.get("message"))
        return dead


async def send_push(tokens: list[str], title: str, body: str, data: dict) -> list[str]:
    """Default push sender used by the growth job."""
    return await PushService(access_token=settings.EXPO_ACCESS_TOKEN).send(tokens, title, body, data)
