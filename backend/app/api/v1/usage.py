"""Plan usage for the signed-in user: what they have used this month and what their plan allows."""
from typing import Optional

from fastapi import APIRouter, Depends, Header
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_database
from app.dependencies.auth import get_current_user
from app.repositories.user_repository import UserInDB
from app.services.plans import UsageService
from app.utils.platform import PLATFORM_HEADER, client_platform_for_limits

router = APIRouter()


@router.get("/usage")
async def get_usage(
    db: AsyncIOMotorDatabase = Depends(get_database),
    current_user: UserInDB = Depends(get_current_user),
    x_client_platform: Optional[str] = Header(None, alias=PLATFORM_HEADER),
    user_agent: Optional[str] = Header(None),
):
    """Monthly invoice and extraction usage, limits (null = unlimited) and the reset date. The apps (``X-Client-Platform``) get no ``payments_enabled``."""
    return await UsageService(db).summary(current_user, platform=client_platform_for_limits(x_client_platform, user_agent))
