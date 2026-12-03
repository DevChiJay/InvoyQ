"""Growth: one-click unsubscribe (no login), push token registration, in-app review prompt."""

from datetime import datetime
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import RedirectResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.core.config import settings
from app.db.mongo import get_database
from app.dependencies.auth import get_current_user
from app.repositories.push_token_repository import PushTokenRepository
from app.repositories.user_repository import UserInDB, UserRepository
from app.services.growth.review import should_request_review
from app.services.growth.unsubscribe import read_unsubscribe_token

router = APIRouter()


async def _unsubscribe(token: str, db: AsyncIOMotorDatabase) -> None:
    user_id = read_unsubscribe_token(token)
    try:
        found = bool(user_id) and await UserRepository(db).set_growth_email_opt_out(user_id, True)
    except ValueError:  # not an ObjectId
        found = False
    if not found:
        raise HTTPException(status_code=400, detail="Invalid unsubscribe link")


@router.get("/growth/unsubscribe")
async def unsubscribe_link(token: str = ""):
    """The "Stop these emails" footer link. Opens a web page with a confirm button (which POSTs
    here) instead of opting out, so mail link scanners that prefetch GET links change nothing."""
    query = urlencode({"token": token})
    return RedirectResponse(
        f"{settings.FRONTEND_URL.rstrip('/')}/unsubscribe?{query}", status_code=status.HTTP_303_SEE_OTHER
    )


@router.post("/growth/unsubscribe")
async def unsubscribe_one_click(token: str = "", db: AsyncIOMotorDatabase = Depends(get_database)):
    """Opt out of growth emails: RFC 8058 one-click POST from mail clients (List-Unsubscribe-Post)
    and the confirm button on the web /unsubscribe page."""
    await _unsubscribe(token, db)
    return {"status": "unsubscribed"}


class PushTokenIn(BaseModel):
    token: str = Field(min_length=1, max_length=255)
    platform: Literal["ios", "android"]


@router.post("/me/push-tokens", status_code=status.HTTP_204_NO_CONTENT)
async def register_push_token(
    body: PushTokenIn,
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """Register (or refresh) this device's Expo push token for the signed-in user."""
    await PushTokenRepository(db).upsert(current_user.id, body.token.strip(), body.platform)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/me/push-tokens/{token}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_push_token(
    token: str,
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """Forget this device's token (sign-out). Idempotent."""
    await PushTokenRepository(db).delete_for_user(current_user.id, token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/invoice-shared")
async def invoice_shared(
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """The app calls this after a successful invoice share/download. Counts it and says whether
    to show the OS review prompt now (3rd share, then at most every 90 days)."""
    user = await UserRepository(db).increment_invoice_share_count(current_user.id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "request_review": should_request_review(
            user.invoice_share_count, user.review_prompt_requested_at, datetime.utcnow()
        )
    }


@router.post("/me/review-prompt", status_code=status.HTTP_204_NO_CONTENT)
async def review_prompt_requested(
    current_user: UserInDB = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """The app asked the OS to show its review prompt; remember when (the OS decides whether it shows)."""
    await UserRepository(db).set_review_prompt_requested(current_user.id, datetime.utcnow())
    return Response(status_code=status.HTTP_204_NO_CONTENT)
