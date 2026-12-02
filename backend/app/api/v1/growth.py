"""Growth messages: one-click unsubscribe (no login) and push token registration."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import RedirectResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel, Field

from app.core.config import settings
from app.db.mongo import get_database
from app.dependencies.auth import get_current_user
from app.repositories.push_token_repository import PushTokenRepository
from app.repositories.user_repository import UserInDB, UserRepository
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
async def unsubscribe_link(token: str = "", db: AsyncIOMotorDatabase = Depends(get_database)):
    """The "Stop these emails" link: opt out, then show the confirmation page."""
    await _unsubscribe(token, db)
    return RedirectResponse(f"{settings.FRONTEND_URL.rstrip('/')}/unsubscribed", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/growth/unsubscribe")
async def unsubscribe_one_click(token: str = "", db: AsyncIOMotorDatabase = Depends(get_database)):
    """RFC 8058 one-click unsubscribe, POSTed by mail clients from the List-Unsubscribe header."""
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
