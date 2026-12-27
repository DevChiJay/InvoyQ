from fastapi import APIRouter, Depends, HTTPException

from app.dependencies.auth import get_current_user
from app.repositories.user_repository import UserInDB
from app.core.rate_limiter import email_send_rate_limiter

router = APIRouter()


@router.post("/send-reminder", dependencies=[Depends(email_send_rate_limiter.dependency())])
async def send_reminder(
    invoice_id: str,
    current_user: UserInDB = Depends(get_current_user)
):
    """
    Not available: nothing was ever sent, although the web app said it was. Kept so an old open tab
    gets an honest error. It no longer changes the invoice.
    """
    raise HTTPException(status_code=501, detail="Reminders aren't available yet. Nothing was sent.")
