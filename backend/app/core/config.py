from datetime import date
from decimal import Decimal
from pydantic import BaseModel, model_validator
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

_FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")


def parse_ship_date(value: str | None) -> date | None:
    """GROWTH_SHIP_DATE (YYYY-MM-DD) as a date; blank means unset. A bad value fails at startup.

    Field defaults are not validated by pydantic, so the env text must be parsed here: a raw
    string would make every growth-message date comparison raise.
    """
    value = (value or "").strip()
    return date.fromisoformat(value) if value else None


class Settings(BaseModel):
    ENV: str = os.getenv("ENV", "development")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-key")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7  # Refresh tokens last 30 days
    # Extraction settings
    EXTRACTOR_PROVIDER: str = os.getenv("EXTRACTOR_PROVIDER", "openai")  # openai only
    OPENAI_API_KEY: str | None = os.getenv("OPENAI_API_KEY")

    # Storage settings
    STORAGE_PROVIDER: str = os.getenv("STORAGE_PROVIDER", "local")  # local | supabase (future)
    STORAGE_LOCAL_DIR: str = os.getenv("STORAGE_LOCAL_DIR", os.path.abspath(os.path.join(os.getcwd(), "generated")))

    # App base URL (used to build public-ish URLs in dev)
    APP_BASE_URL: str = os.getenv("APP_BASE_URL", "http://localhost:8000")

    # Plan limits (calendar month, UTC). Pro is unlimited unless PRO_EXTRACTIONS_PER_MONTH is set.
    FREE_INVOICES_PER_MONTH: int = int(os.getenv("FREE_INVOICES_PER_MONTH", "100"))
    FREE_EXTRACTIONS_PER_MONTH: int = int(os.getenv("FREE_EXTRACTIONS_PER_MONTH", "10"))
    PRO_EXTRACTIONS_PER_MONTH: int | None = (
        int(os.environ["PRO_EXTRACTIONS_PER_MONTH"]) if os.getenv("PRO_EXTRACTIONS_PER_MONTH") else None
    )

    # Payments. PAYMENTS_ENABLED=false in the environment forces payments off; otherwise the value is
    # derived below and is true only when both PAYSTACK_SECRET_KEY and PAYSTACK_PLAN_CODE_NGN are set.
    PAYMENTS_ENABLED: bool = os.getenv("PAYMENTS_ENABLED", "true").lower() != "false"
    PAYSTACK_SECRET_KEY: str | None = os.getenv("PAYSTACK_SECRET_KEY") or None
    PAYSTACK_PUBLIC_KEY: str | None = os.getenv("PAYSTACK_PUBLIC_KEY") or None  # only used for the mixed-key check
    PAYSTACK_PLAN_CODE_NGN: str | None = os.getenv("PAYSTACK_PLAN_CODE_NGN") or None
    PAYSTACK_CALLBACK_URL: str = (
        os.getenv("PAYSTACK_CALLBACK_URL") or f"{_FRONTEND_URL.rstrip('/')}/dashboard/settings/billing/return"
    )
    PAYSTACK_BASE_URL: str = os.getenv("PAYSTACK_BASE_URL", "https://api.paystack.co")
    PRO_PRICE_NGN_KOBO: int = int(os.getenv("PRO_PRICE_NGN_KOBO", "1500000"))  # ₦15,000 / month

    # Payment links (customers pay invoices into the vendor's own bank). Off until explicitly enabled;
    # needs PAYSTACK_SECRET_KEY only. The fee is InvoyQ's share on the Free plan; Pro pays none.
    PAYMENT_LINKS_ENABLED: bool = os.getenv("PAYMENT_LINKS_ENABLED", "false").lower() == "true"
    PAYMENT_LINK_FEE_PERCENT: Decimal = Decimal(os.getenv("PAYMENT_LINK_FEE_PERCENT") or "1")
    PAYMENT_LINK_FEE_CAP_KOBO: int = int(os.getenv("PAYMENT_LINK_FEE_CAP_KOBO") or "100000")  # ₦1,000
    # Paystack doesn't let our account create subaccounts through the API yet, so an admin attaches them.
    # true = create one and activate it as soon as a vendor submits their bank details.
    PAYOUT_AUTO_CREATE: bool = os.getenv("PAYOUT_AUTO_CREATE", "false").lower() == "true"
    PAYOUT_ALERT_EMAIL: str = os.getenv("PAYOUT_ALERT_EMAIL") or "support@devchi.me"

    # Growth messages (email nudges, push). Off until explicitly enabled.
    GROWTH_EMAILS_ENABLED: bool = os.getenv("GROWTH_EMAILS_ENABLED", "false").lower() == "true"
    PUSH_ENABLED: bool = os.getenv("PUSH_ENABLED", "false").lower() == "true"
    EXPO_ACCESS_TOKEN: str | None = os.getenv("EXPO_ACCESS_TOKEN") or None
    GROWTH_SEND_WINDOW: str = os.getenv("GROWTH_SEND_WINDOW", "09-19")  # Africa/Lagos hours, "start-end"
    # Users verified before this date (YYYY-MM-DD) get no welcome email / nudge 1.
    GROWTH_SHIP_DATE: date | None = parse_ship_date(os.getenv("GROWTH_SHIP_DATE"))
    # Screenshot shown in nudge 1; the email has no image while this is empty.
    GROWTH_NUDGE1_IMAGE_URL: str = os.getenv("GROWTH_NUDGE1_IMAGE_URL", "").strip()
    
    # Email/SMTP settings for email verification
    SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str | None = os.getenv("SMTP_USER")
    SMTP_PASSWORD: str | None = os.getenv("SMTP_PASSWORD")
    # Gmail requires FROM email to match authenticated user
    SMTP_FROM_EMAIL: str = os.getenv("SMTP_FROM_EMAIL") or os.getenv("SMTP_USER") or "hello@invoyq.com"
    SMTP_FROM_NAME: str = os.getenv("SMTP_FROM_NAME", "InvoYQ")
    SMTP_USE_TLS: bool = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
    SMTP_USE_SSL: bool = os.getenv("SMTP_USE_SSL", "false").lower() == "true"
    
    # Frontend URL for email verification links
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:3000")
    
    # Mobile app scheme for deep linking
    MOBILE_APP_SCHEME: str = os.getenv("MOBILE_APP_SCHEME", "invoyq")
    
    # Google OAuth settings
    GOOGLE_CLIENT_ID: str | None = os.getenv("GOOGLE_CLIENT_ID")
    GOOGLE_CLIENT_SECRET: str | None = os.getenv("GOOGLE_CLIENT_SECRET")
    GOOGLE_REDIRECT_URI: str = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/v1/auth/google/callback")
    # Extra client ids (comma-separated, e.g. the iOS and Android ones) whose ID tokens
    # /v1/auth/google/mobile accepts, in addition to GOOGLE_CLIENT_ID.
    GOOGLE_ALLOWED_CLIENT_IDS: str = os.getenv("GOOGLE_ALLOWED_CLIENT_IDS", "")

    def google_audiences(self) -> list[str]:
        """Client ids an ID token's `aud` may match: GOOGLE_CLIENT_ID plus GOOGLE_ALLOWED_CLIENT_IDS."""
        ids = [self.GOOGLE_CLIENT_ID] if self.GOOGLE_CLIENT_ID else []
        ids += [c.strip() for c in self.GOOGLE_ALLOWED_CLIENT_IDS.split(",") if c.strip()]
        return list(dict.fromkeys(ids))

    # Shared secret for GET /v1/stats/overview (sent as "Authorization: Bearer <token>").
    # Unset = the endpoint answers 503, never public.
    STATS_API_TOKEN: str | None = os.getenv("STATS_API_TOKEN") or None

    # MongoDB settings
    MONGODB_URI: str = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    MONGODB_DB_NAME: str = os.getenv("MONGODB_DB_NAME", "invoyq")
    MONGODB_MAX_POOL_SIZE: int = int(os.getenv("MONGODB_MAX_POOL_SIZE", "50"))
    MONGODB_MIN_POOL_SIZE: int = int(os.getenv("MONGODB_MIN_POOL_SIZE", "10"))
    
    # Logging settings
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_DIR: str = os.getenv("LOG_DIR", "./logs")
    LOG_FILE_MAX_BYTES: int = int(os.getenv("LOG_FILE_MAX_BYTES", str(10 * 1024 * 1024)))  # 10MB
    LOG_FILE_BACKUP_COUNT: int = int(os.getenv("LOG_FILE_BACKUP_COUNT", "5"))

    @model_validator(mode="after")
    def _derive_payments_enabled(self):
        self.PAYMENTS_ENABLED = bool(
            self.PAYMENTS_ENABLED and self.PAYSTACK_SECRET_KEY and self.PAYSTACK_PLAN_CODE_NGN
        )
        self.PAYMENT_LINKS_ENABLED = bool(self.PAYMENT_LINKS_ENABLED and self.PAYSTACK_SECRET_KEY)
        if not 0 <= self.PAYMENT_LINK_FEE_PERCENT < 50 or self.PAYMENT_LINK_FEE_CAP_KOBO < 0:
            raise ValueError("PAYMENT_LINK_FEE_PERCENT must be 0-50 and PAYMENT_LINK_FEE_CAP_KOBO not negative")
        return self

    class Config:
        arbitrary_types_allowed = True

settings = Settings()
