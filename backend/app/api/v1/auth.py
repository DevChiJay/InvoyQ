from datetime import datetime, timedelta
from typing import Optional
import asyncio
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, Header
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.db.mongo import get_database
from app.repositories.user_repository import UserRepository
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.schemas.auth import Token, TokenRefresh, AccessToken, GoogleAuthRequest
from app.schemas.user import UserCreate, UserOut, EmailVerificationResponse, ResendVerificationRequest, PasswordResetRequest
from app.core.security import verify_password, get_password_hash
from app.services.email import email_service
from app.core.rate_limiter import auth_rate_limiter, password_reset_rate_limiter
from app.utils.platform import PLATFORM_HEADER, resolve_platform
from app.jobs.nudges import send_welcome_now

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/v1/auth/login")


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def _send_welcome(db: AsyncIOMotorDatabase, user_id: str) -> None:
    """Welcome email right after verification. Runs as a background task so slow SMTP never
    stalls the auth request; the job sends it later if this fails before the message is claimed."""
    try:
        await send_welcome_now(db, user_id)
    except Exception as exc:
        logger.warning("Welcome email for user %s failed: %s", user_id, type(exc).__name__)


async def _queue_welcome(background_tasks: Optional[BackgroundTasks], db: AsyncIOMotorDatabase, user_id: str) -> None:
    """Queue the welcome to run after the response; without a BackgroundTasks (direct calls) send it now."""
    if background_tasks is not None:
        background_tasks.add_task(_send_welcome, db, user_id)
    else:
        await _send_welcome(db, user_id)


def generate_verification_token() -> str:
    """Generate a secure random verification token"""
    return secrets.token_urlsafe(32)


async def send_verification_email(user_id: str, email: str, full_name: str, db: AsyncIOMotorDatabase, registration_source: str = "web") -> bool:
    """Generate verification token and send email to user"""
    user_repo = UserRepository(db)
    
    # Generate token and set expiry (24 hours)
    verification_token = generate_verification_token()
    verification_token_expires = datetime.utcnow() + timedelta(hours=24)
    
    await user_repo.update(
        user_id,
        {
            "verification_token": verification_token,
            "verification_token_expires": verification_token_expires
        }
    )
    
    # Create verification URL with source parameter
    verification_url = f"{settings.FRONTEND_URL}/verify-email?token={verification_token}&source={registration_source}"
    
    # Send email
    return email_service.send_verification_email(
        to_email=email,
        verification_url=verification_url,
        full_name=full_name
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(auth_rate_limiter.dependency())])
async def register(
    user_in: UserCreate,
    db: AsyncIOMotorDatabase = Depends(get_database),
    x_client_platform: Optional[str] = Header(None, alias=PLATFORM_HEADER),
):
    user_repo = UserRepository(db)
    registration_source = resolve_platform(x_client_platform, user_in.registration_source)
    
    existing = await user_repo.get_by_email(user_in.email)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Create user (not verified initially)
    user = await user_repo.create_user(
        email=user_in.email,
        full_name=user_in.full_name,
        hashed_password=get_password_hash(user_in.password),
        is_verified=False,
        registration_source=registration_source,
        referral_source=user_in.referral_source,
        referral_source_other=user_in.referral_source_other,
    )
    
    # Send verification email (don't fail registration if email fails)
    try:
        await send_verification_email(
            user.id, 
            user.email, 
            user.full_name, 
            db,
            registration_source
        )
    except Exception as e:
        # Log error but don't fail registration
        print(f"Failed to send verification email: {e}")
    
    return user


@router.post("/login", response_model=Token, dependencies=[Depends(auth_rate_limiter.dependency())])
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncIOMotorDatabase = Depends(get_database),
    x_device_id: Optional[str] = Header(None)
):
    user_repo = UserRepository(db)
    refresh_token_repo = RefreshTokenRepository(db)
    
    user = await user_repo.get_by_email(form_data.username)
    if not user or not user.hashed_password or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    
    # Check if email is verified
    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="Email not verified. Please check your email for verification link."
        )
    
    # Create access token
    access_token = create_access_token({"sub": user.id})
    
    # Create refresh token
    refresh_token_doc = await refresh_token_repo.create_refresh_token(
        user_id=user.id,
        expires_delta=timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        device_id=x_device_id
    )
    
    return {
        "access_token": access_token,
        "refresh_token": refresh_token_doc.token,
        "token_type": "bearer"
    }


@router.get("/verify-email", response_model=EmailVerificationResponse)
async def verify_email(
    token: str,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """Verify user's email address using the token from email link"""
    user_repo = UserRepository(db)
    
    user = await user_repo.get_by_verification_token(token)
    
    if not user:
        raise HTTPException(status_code=400, detail="Invalid verification token")
    
    # Check if token has expired
    if user.verification_token_expires and user.verification_token_expires < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Verification token has expired. Please request a new one.")
    
    # Mark user as verified
    await user_repo.verify_email(user.id)
    background_tasks.add_task(_send_welcome, db, user.id)
    
    return {
        "message": "Email verified successfully! You can now log in.",
        "email": user.email,
        "registration_source": user.registration_source or "web"
    }


@router.post("/resend-verification", response_model=dict, dependencies=[Depends(password_reset_rate_limiter.dependency())])
async def resend_verification(request: ResendVerificationRequest, db: AsyncIOMotorDatabase = Depends(get_database)):
    """Resend verification email to user"""
    user_repo = UserRepository(db)
    
    user = await user_repo.get_by_email(request.email)
    
    if not user:
        # Don't reveal if email exists or not for security
        return {"message": "If the email exists and is not verified, a verification email has been sent."}
    
    if user.is_verified:
        raise HTTPException(status_code=400, detail="Email is already verified")
    
    # Send verification email
    try:
        success = await send_verification_email(
            user.id, 
            user.email, 
            user.full_name, 
            db,
            user.registration_source or "web"
        )
        if not success:
            raise HTTPException(status_code=500, detail="Failed to send verification email. Please try again later.")
    except Exception as e:
        print(f"Failed to send verification email: {e}")
        raise HTTPException(status_code=500, detail="Failed to send verification email. Please try again later.")
    
    return {"message": "Verification email sent successfully. Please check your inbox."}


# ==================== Google OAuth ====================
import logging
from urllib.parse import urlencode
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests

logger = logging.getLogger(__name__)


def _is_true(value) -> bool:
    """Google puts a boolean in ID tokens, but some endpoints return the string "true"."""
    return value is True or str(value).lower() == "true"


async def _find_or_create_google_user(
    user_repo: UserRepository,
    id_info: dict,
    registration_source: str = "web",
    background_tasks: Optional[BackgroundTasks] = None,
):
    """
    Resolve a verified Google ID token payload to a user, creating or linking as needed.

    Shared by the browser callback and the mobile ID-token endpoint so the two can't drift.
    Raises HTTPException(400/409) for identities we must not sign in.
    """
    google_user_id = id_info["sub"]
    email = (id_info.get("email") or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="Email not provided by Google")
    # Linking an existing account by email is only safe if Google vouches for that email.
    if not _is_true(id_info.get("email_verified")):
        raise HTTPException(
            status_code=400,
            detail="Your Google email address isn't verified, so we can't sign you in with it.",
        )
    full_name = id_info.get("name", "")
    avatar_url = id_info.get("picture")

    user = await user_repo.get_by_oauth(provider="google", provider_id=google_user_id)
    if not user:
        user = await user_repo.get_by_email(email)  # case-insensitive
        if (
            user
            and user.oauth_provider == "google"
            and user.oauth_provider_id
            and user.oauth_provider_id != google_user_id
        ):
            raise HTTPException(
                status_code=409,
                detail="This email is already linked to a different Google account.",
            )

    if user:
        update_data = {}
        if not user.oauth_provider:
            update_data["oauth_provider"] = "google"
            update_data["oauth_provider_id"] = google_user_id
        if not user.avatar_url and avatar_url:
            update_data["avatar_url"] = avatar_url
        newly_verified = not user.is_verified
        if newly_verified:
            update_data["is_verified"] = True  # Google verified the email (checked above)
            update_data["verified_at"] = datetime.utcnow()
        if update_data:
            await user_repo.update(user.id, update_data)
            user = await user_repo.get_by_id(user.id)
        if newly_verified:
            await _queue_welcome(background_tasks, user_repo.db, user.id)
        return user

    user = await user_repo.create_user(
        email=email,
        full_name=full_name,
        oauth_provider="google",
        oauth_provider_id=google_user_id,
        avatar_url=avatar_url,
        is_verified=True,
        hashed_password=None,  # No password for OAuth users until they set one
        registration_source=registration_source,
    )  # created verified, so verified_at is now
    await _queue_welcome(background_tasks, user_repo.db, user.id)
    return user


@router.get("/google/login")
def google_login():
    """Redirect user to Google OAuth consent screen"""
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=500, detail="Google OAuth not configured")
    
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "offline",
        "prompt": "select_account",
    }
    
    auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"
    return {"auth_url": auth_url}


@router.get("/google/callback")
async def google_callback(
    code: str,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """Handle Google OAuth callback (web flow) and create/login user"""
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Google OAuth not configured")

    import httpx
    try:
        user_repo = UserRepository(db)

        # Exchange authorization code for access token
        token_url = "https://oauth2.googleapis.com/token"
        token_data = {
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        }

        async with httpx.AsyncClient() as client:
            token_response = await client.post(token_url, data=token_data)
            token_response.raise_for_status()
            tokens = token_response.json()

        # Verify and decode the ID token
        id_info = id_token.verify_oauth2_token(
            tokens["id_token"],
            google_requests.Request(),
            settings.GOOGLE_CLIENT_ID
        )

        user = await _find_or_create_google_user(user_repo, id_info, background_tasks=background_tasks)

        # Generate JWT access token
        access_token = create_access_token({"sub": user.id})

        # Redirect to frontend with token
        redirect_url = f"{settings.FRONTEND_URL}/auth/callback?token={access_token}"

        from fastapi.responses import RedirectResponse
        return RedirectResponse(url=redirect_url)

    except HTTPException:
        raise
    except httpx.HTTPStatusError as e:
        logger.warning("Google code exchange failed: %s", e)
        raise HTTPException(status_code=400, detail="Failed to exchange code for token")
    except ValueError as e:
        logger.warning("Rejected Google ID token (web callback): %s", e)
        raise HTTPException(status_code=400, detail="Invalid Google token")
    except Exception:
        logger.exception("Google OAuth callback failed")
        raise HTTPException(status_code=500, detail="OAuth error")


@router.post("/google/mobile", response_model=Token, dependencies=[Depends(auth_rate_limiter.dependency())])
async def google_mobile_auth(
    auth_request: GoogleAuthRequest,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database),
    x_client_platform: Optional[str] = Header(None, alias=PLATFORM_HEADER),
):
    """
    Authenticate mobile users with Google ID token.
    Mobile apps use native Google Sign-In and send the ID token directly.

    The token's audience must be GOOGLE_CLIENT_ID (the web client id, which native
    sign-in uses when configured with `webClientId`) or one of GOOGLE_ALLOWED_CLIENT_IDS.
    """
    audiences = settings.google_audiences()
    if not audiences:
        raise HTTPException(status_code=500, detail="Google OAuth not configured")

    try:
        id_info = id_token.verify_oauth2_token(
            auth_request.id_token,
            google_requests.Request(),
            audiences,
        )
    except ValueError as e:
        # Bad signature, expired, or wrong audience. Details go to the log, not the client.
        logger.warning("Rejected Google ID token (mobile): %s", e)
        raise HTTPException(status_code=400, detail="Invalid Google ID token")

    user_repo = UserRepository(db)
    refresh_token_repo = RefreshTokenRepository(db)

    # Only used when this creates the account; old app builds send no header → legacy "mobile".
    registration_source = resolve_platform(x_client_platform, "mobile")
    user = await _find_or_create_google_user(
        user_repo, id_info, registration_source=registration_source, background_tasks=background_tasks
    )

    access_token = create_access_token({"sub": user.id})
    refresh_token_doc = await refresh_token_repo.create_refresh_token(
        user_id=user.id,
        expires_delta=timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        device_id=auth_request.device_id
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token_doc.token,
        "token_type": "bearer"
    }


@router.post("/refresh", response_model=Token, dependencies=[Depends(auth_rate_limiter.dependency())])
async def refresh_token(
    token_data: TokenRefresh,
    db: AsyncIOMotorDatabase = Depends(get_database),
    x_device_id: Optional[str] = Header(None)
):
    """
    Refresh access token using refresh token.
    
    Implements token rotation: Each refresh invalidates the old refresh token
    and issues a new one. If a revoked token is reused, all user sessions are revoked
    to prevent token theft.
    """
    refresh_token_repo = RefreshTokenRepository(db)
    
    # Check if token was already used (reuse detection)
    if await refresh_token_repo.detect_token_reuse(token_data.refresh_token):
        # Security breach detected - revoke all user tokens
        token_doc = await refresh_token_repo.get_by_token(token_data.refresh_token)
        if token_doc:
            await refresh_token_repo.revoke_all_user_tokens(token_doc.user_id)
        
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token reuse detected. All sessions have been revoked for security."
        )
    
    # Validate refresh token
    if not await refresh_token_repo.is_valid(token_data.refresh_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token"
        )
    
    # Get token document
    token_doc = await refresh_token_repo.get_by_token(token_data.refresh_token)
    if not token_doc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token"
        )
    
    # Create new access token
    access_token = create_access_token({"sub": token_doc.user_id})
    
    # Create new refresh token (rotation)
    new_refresh_token_doc = await refresh_token_repo.create_refresh_token(
        user_id=token_doc.user_id,
        expires_delta=timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        device_id=x_device_id or token_doc.device_id
    )
    
    # Revoke old refresh token
    await refresh_token_repo.revoke_token(
        token_data.refresh_token,
        replaced_by_token=new_refresh_token_doc.token
    )
    
    return {
        "access_token": access_token,
        "refresh_token": new_refresh_token_doc.token,
        "token_type": "bearer"
    }


@router.post("/logout")
async def logout(
    token_data: TokenRefresh,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    """
    Logout user by revoking their refresh token.
    """
    refresh_token_repo = RefreshTokenRepository(db)
    
    # Revoke the refresh token
    await refresh_token_repo.revoke_token(token_data.refresh_token)
    
    return {"message": "Logged out successfully"}


# ==================== Password Reset ====================

@router.post("/request-password-reset", dependencies=[Depends(password_reset_rate_limiter.dependency())])
async def request_password_reset(
    request: ResendVerificationRequest,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    """Request a password reset email"""
    user_repo = UserRepository(db)
    
    user = await user_repo.get_by_email(request.email)
    
    # Don't reveal if email exists or not for security
    if not user:
        return {"message": "If the email exists, a password reset link has been sent."}
    
    # Generate reset token and expiry (1 hour)
    reset_token = generate_verification_token()
    reset_token_expires = datetime.utcnow() + timedelta(hours=1)
    
    await user_repo.update(
        user.id,
        {
            "password_reset_token": reset_token,
            "password_reset_token_expires": reset_token_expires
        }
    )
    
    # Send password reset email
    try:
        # Use mobile app deep link for password reset
        reset_url = f"{settings.FRONTEND_URL}/reset-password?token={reset_token}"
        await asyncio.to_thread(
            email_service.send_password_reset_email,
            to_email=user.email,
            user_name=user.full_name,
            reset_url=reset_url,
        )
    except Exception as e:
        print(f"Failed to send password reset email: {e}")
        # Don't fail the request even if email fails
    
    return {"message": "If the email exists, a password reset link has been sent."}


@router.post("/reset-password")
async def reset_password(
    request: PasswordResetRequest,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    """Reset password using reset token"""
    user_repo = UserRepository(db)
    
    # Find user by reset token
    user = await user_repo.get_by_password_reset_token(request.token)
    
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")
    
    # Check if token has expired
    if user.password_reset_token_expires and user.password_reset_token_expires < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Reset token has expired. Please request a new one.")
    
    # Hash new password
    hashed_password = get_password_hash(request.new_password)
    
    # Update password and clear reset token
    await user_repo.update(
        user.id,
        {
            "hashed_password": hashed_password,
            "password_reset_token": None,
            "password_reset_token_expires": None
        }
    )
    
    return {"message": "Password reset successfully"}
