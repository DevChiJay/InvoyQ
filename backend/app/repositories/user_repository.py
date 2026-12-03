"""
User repository for MongoDB operations.

Handles user CRUD operations, authentication queries,
and profile management.
"""

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from app.repositories.base import BaseRepository
from app.schemas.user import UserOut, UserCreate, UserUpdate, normalize_email
from typing import Optional
from datetime import datetime, timedelta
from pydantic import Field
import re


class UserInDB(UserOut):
    """User document model for MongoDB storage."""
    id: str = Field(alias="_id")
    hashed_password: Optional[str] = None
    is_active: bool = True
    is_pro: bool = False
    is_admin: bool = False
    subscription_status: Optional[str] = None
    subscription_provider: Optional[str] = None
    subscription_provider_id: Optional[str] = None
    subscription_start_date: Optional[datetime] = None
    subscription_end_date: Optional[datetime] = None
    # Paystack's own next charge date (the end date carries a one-day buffer on top of it)
    subscription_next_payment_date: Optional[datetime] = None
    subscription_updated_at: Optional[datetime] = None

    # Paystack subscription (internal; never part of API responses)
    paystack_customer_code: Optional[str] = None
    paystack_subscription_code: Optional[str] = None
    paystack_email_token: Optional[str] = None
    
    # Business/Profile details
    avatar_url: Optional[str] = None
    phone: Optional[str] = None
    company_name: Optional[str] = None
    company_logo_url: Optional[str] = None
    company_address: Optional[str] = None
    tax_id: Optional[str] = None
    website: Optional[str] = None
    
    created_at: datetime
    updated_at: datetime
    
    # OAuth fields
    oauth_provider: Optional[str] = None
    oauth_provider_id: Optional[str] = None
    
    # Email verification
    verification_token: Optional[str] = None
    verification_token_expires: Optional[datetime] = None
    
    # Password reset
    password_reset_token: Optional[str] = None
    password_reset_token_expires: Optional[datetime] = None
    
    # Registration source tracking
    registration_source: Optional[str] = "web"  # "web", "ios", "android" (or legacy "mobile")

    # "How did you hear about InvoyQ?"
    referral_source: Optional[str] = None
    referral_source_other: Optional[str] = None

    # Growth messages
    verified_at: Optional[datetime] = None  # set when the email is verified (signup time for Google users)
    growth_email_opt_out: bool = False
    growth_email_opt_out_at: Optional[datetime] = None
    push_opt_out: bool = False
    review_prompt_requested_at: Optional[datetime] = None
    invoice_share_count: int = 0
    
    class Config:
        populate_by_name = True


class UserRepository(BaseRepository[UserInDB]):
    """Repository for user operations."""
    
    def __init__(self, db: AsyncIOMotorDatabase):
        super().__init__(db, "users", UserInDB)
    
    async def get_by_email(self, email: str) -> Optional[UserInDB]:
        """
        Find user by email address.
        
        Args:
            email: User email address
            
        Returns:
            User document or None if not found
            
        Matching is case-insensitive: the normalized (trimmed, lower-cased) email is tried
        first, then an anchored case-insensitive match for accounts created before emails
        were normalized.

        Example:
            user = await user_repo.get_by_email("Test@Example.com")
        """
        normalized = normalize_email(email)
        if not normalized:
            return None
        user = await self.get_one({"email": normalized})
        if user:
            return user
        return await self.get_one(
            {"email": {"$regex": f"^{re.escape(normalized)}$", "$options": "i"}}
        )
    
    async def get_by_oauth(
        self,
        provider: str,
        provider_id: str
    ) -> Optional[UserInDB]:
        """
        Find user by OAuth provider and ID.
        
        Args:
            provider: OAuth provider name (e.g., "google")
            provider_id: Provider's user ID
            
        Returns:
            User document or None if not found
            
        Example:
            user = await user_repo.get_by_oauth("google", "123456789")
        """
        return await self.get_one({
            "oauth_provider": provider,
            "oauth_provider_id": provider_id
        })
    
    async def get_by_verification_token(self, token: str) -> Optional[UserInDB]:
        """
        Find user by verification token.
        
        Args:
            token: Email verification token
            
        Returns:
            User document or None if not found
            
        Example:
            user = await user_repo.get_by_verification_token("abc123...")
        """
        return await self.get_one({"verification_token": token})
    
    async def get_by_password_reset_token(self, token: str) -> Optional[UserInDB]:
        """
        Find user by password reset token.
        
        Args:
            token: Password reset token
            
        Returns:
            User document or None if not found
            
        Example:
            user = await user_repo.get_by_password_reset_token("xyz789...")
        """
        return await self.get_one({"password_reset_token": token})
    
    async def create_user(
        self,
        email: str,
        full_name: str,
        hashed_password: Optional[str] = None,
        oauth_provider: Optional[str] = None,
        oauth_provider_id: Optional[str] = None,
        avatar_url: Optional[str] = None,
        is_verified: bool = False,
        registration_source: str = "web",
        referral_source: Optional[str] = None,
        referral_source_other: Optional[str] = None,
    ) -> UserInDB:
        """
        Create a new user.
        
        Args:
            email: User email address
            full_name: User's full name
            hashed_password: Hashed password (optional for OAuth users)
            oauth_provider: Optional OAuth provider
            oauth_provider_id: Optional OAuth provider user ID
            avatar_url: Optional avatar URL
            is_verified: Email verification status
            registration_source: Platform of registration ("web", "ios", "android"; legacy "mobile")
            referral_source: "How did you hear about InvoyQ?" answer
            referral_source_other: Free text when referral_source is "other"
            
        Returns:
            Created user document
            
        Example:
            user = await user_repo.create_user(
                email="test@example.com",
                full_name="Test User",
                hashed_password=hash_password("secret"),
                registration_source="ios"
            )
        """
        now = datetime.utcnow()
        doc = {
            "email": normalize_email(email),
            "full_name": full_name,
            "hashed_password": hashed_password,
            "is_active": True,
            "is_verified": is_verified,
            "is_pro": False,
            "subscription_status": None,
            "oauth_provider": oauth_provider,
            "oauth_provider_id": oauth_provider_id,
            "avatar_url": avatar_url,
            "registration_source": registration_source,
            "referral_source": referral_source,
            "referral_source_other": referral_source_other,
            "verified_at": now if is_verified else None,
            "growth_email_opt_out": False,
            "push_opt_out": False,
            "created_at": now,
            "updated_at": now
        }
        
        result = await self.collection.insert_one(doc)
        doc["_id"] = str(result.inserted_id)
        
        return UserInDB(**doc)
    
    async def update_user(
        self,
        user_id: str,
        update_data: UserUpdate
    ) -> Optional[UserInDB]:
        """
        Update user profile.
        
        Args:
            user_id: User ID
            update_data: Fields to update
            
        Returns:
            Updated user or None if not found
            
        Example:
            user = await user_repo.update_user(
                user_id,
                UserUpdate(full_name="John Doe", company_name="Acme Corp")
            )
        """
        return await self.update(user_id, update_data)
    
    async def verify_email(self, user_id: str) -> Optional[UserInDB]:
        """
        Mark user's email as verified (recording verified_at) and clear verification token.
        
        Args:
            user_id: User ID
            
        Returns:
            Updated user or None if not found
        """
        result = await self.collection.find_one_and_update(
            {"_id": self._to_object_id(user_id)},
            {
                "$set": {
                    "is_verified": True,
                    "verified_at": datetime.utcnow(),
                    "updated_at": datetime.utcnow()
                },
                "$unset": {
                    "verification_token": "",
                    "verification_token_expires": ""
                }
            },
            return_document=True
        )
        
        if not result:
            return None
        
        result["_id"] = str(result["_id"])
        return UserInDB(**result)
    
    async def set_growth_email_opt_out(self, user_id: str, opt_out: bool) -> bool:
        """Turn growth emails off (unsubscribe link) or back on. False if the user doesn't exist."""
        now = datetime.utcnow()
        result = await self.collection.update_one(
            {"_id": self._to_object_id(user_id)},
            {"$set": {
                "growth_email_opt_out": opt_out,
                "growth_email_opt_out_at": now if opt_out else None,
                "updated_at": now,
            }},
        )
        return result.matched_count > 0

    async def increment_invoice_share_count(self, user_id: str) -> Optional[UserInDB]:
        """Atomically count one more successful invoice share/download; returns the updated user."""
        doc = await self.collection.find_one_and_update(
            {"_id": self._to_object_id(user_id)},
            {"$inc": {"invoice_share_count": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if not doc:
            return None
        doc["_id"] = str(doc["_id"])
        return UserInDB(**doc)

    async def set_review_prompt_requested(self, user_id: str, at: datetime) -> bool:
        """Record that the OS review prompt was requested. False if the user doesn't exist."""
        result = await self.collection.update_one(
            {"_id": self._to_object_id(user_id)},
            {"$set": {"review_prompt_requested_at": at}},
        )
        return result.matched_count > 0

    async def update_subscription(
        self,
        user_id: str,
        is_pro: bool,
        subscription_status: Optional[str] = None,
        subscription_provider: Optional[str] = None,
        subscription_start_date: Optional[datetime] = None,
        subscription_end_date: Optional[datetime] = None
    ) -> Optional[UserInDB]:
        """
        Update user's subscription status.
        
        Args:
            user_id: User ID
            is_pro: Pro subscription status
            subscription_status: Subscription status string
            subscription_provider: Payment provider
            subscription_start_date: Subscription start date
            subscription_end_date: Subscription end date
            
        Returns:
            Updated user or None if not found
        """
        update_fields = {
            "is_pro": is_pro,
            "updated_at": datetime.utcnow()
        }
        
        if subscription_status is not None:
            update_fields["subscription_status"] = subscription_status
        if subscription_provider is not None:
            update_fields["subscription_provider"] = subscription_provider
        if subscription_start_date is not None:
            update_fields["subscription_start_date"] = subscription_start_date
        if subscription_end_date is not None:
            update_fields["subscription_end_date"] = subscription_end_date
        
        result = await self.collection.find_one_and_update(
            {"_id": self._to_object_id(user_id)},
            {"$set": update_fields},
            return_document=True
        )
        
        if not result:
            return None
        
        result["_id"] = str(result["_id"])
        return UserInDB(**result)
    
    async def deactivate_user(self, user_id: str) -> bool:
        """
        Deactivate a user account.
        
        Args:
            user_id: User ID
            
        Returns:
            True if deactivated, False if not found
        """
        result = await self.collection.update_one(
            {"_id": self._to_object_id(user_id)},
            {
                "$set": {
                    "is_active": False,
                    "updated_at": datetime.utcnow()
                }
            }
        )
        return result.modified_count > 0
    
    async def email_exists(self, email: str) -> bool:
        """
        Check if email is already registered.
        
        Args:
            email: Email address to check
            
        Returns:
            True if email exists, False otherwise
        """
        return await self.get_by_email(email) is not None
    
    async def list_users(
        self,
        search: Optional[str] = None,
        is_active: Optional[bool] = None,
        is_pro: Optional[bool] = None,
        registration_source: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
        sort_by: str = "created_at",
        sort_order: int = -1
    ) -> tuple[list[UserInDB], int]:
        """
        List all users with optional filters (admin only).
        
        Args:
            search: Search by email or full_name
            is_active: Filter by active status
            is_pro: Filter by pro status
            registration_source: Filter by registration source
            skip: Pagination offset
            limit: Maximum results
            sort_by: Field to sort by
            sort_order: 1 for asc, -1 for desc
            
        Returns:
            Tuple of (users list, total count)
        """
        filter_query: dict = {}
        
        if search:
            filter_query["$or"] = [
                {"email": {"$regex": search, "$options": "i"}},
                {"full_name": {"$regex": search, "$options": "i"}}
            ]
        
        if is_active is not None:
            filter_query["is_active"] = is_active
        
        if is_pro is not None:
            filter_query["is_pro"] = is_pro
        
        if registration_source is not None:
            filter_query["registration_source"] = registration_source
        
        # Get total count
        total = await self.collection.count_documents(filter_query)
        
        # Get paginated results
        users = await self.get_many(
            filter_query,
            skip=skip,
            limit=limit,
            sort=[(sort_by, sort_order)]
        )
        
        return users, total
    
    @staticmethod
    def _pro_fields(is_pro: bool, days: Optional[int]) -> dict:
        """Fields written when an admin grants or revokes Pro.

        A grant looks exactly like a paid subscription (status "active", start and end
        dates) so billing pages and limits treat both the same. No `days` means no end date.
        """
        now = datetime.utcnow()
        if is_pro:
            return {
                "is_pro": True,
                "subscription_status": "active",
                "subscription_provider": "admin",
                "subscription_start_date": now,
                "subscription_end_date": now + timedelta(days=days) if days else None,
                "subscription_updated_at": now,
                "updated_at": now,
            }
        return {
            "is_pro": False,
            "subscription_status": "cancelled",
            "subscription_end_date": now,
            "subscription_updated_at": now,
            "updated_at": now,
        }

    async def get_by_paystack_subscription_code(self, code: str) -> Optional[UserInDB]:
        if not code:
            return None
        return await self.get_one({"paystack_subscription_code": code})

    async def get_by_paystack_customer_code(self, code: str) -> Optional[UserInDB]:
        if not code:
            return None
        return await self.get_one({"paystack_customer_code": code})

    async def update_paystack_subscription(
        self,
        user_id: str,
        end_date_at_least: Optional[datetime] = None,
        status_if_extended: Optional[str] = None,
        next_payment_date_at_least: Optional[datetime] = None,
        start_date_at_least: Optional[datetime] = None,
        **fields,
    ) -> bool:
        """Write Paystack subscription fields in one atomic update.

        ``end_date_at_least`` uses Mongo's ``$max`` so ``subscription_end_date`` only ever moves
        forward: replayed or out-of-order events cannot shorten or double-extend the paid period.
        ``status_if_extended`` is written as ``subscription_status`` only when this update moves the
        end date forward (no end date yet, or an earlier one), so a retried old charge cannot
        flip a cancelled subscription back to active. ``next_payment_date_at_least`` moves
        ``subscription_next_payment_date`` (Paystack's own next charge date) forward the same way.
        ``start_date_at_least`` moves ``subscription_start_date`` forward the same way (a replayed
        older charge cannot pull it back). ``subscription_provider`` is always "paystack".
        """
        now = datetime.utcnow()
        oid = self._to_object_id(user_id)
        update: dict = {
            "$set": {
                **fields,
                "subscription_provider": "paystack",
                "subscription_updated_at": now,
                "updated_at": now,
            }
        }
        if next_payment_date_at_least is not None:
            update["$max"] = {"subscription_next_payment_date": next_payment_date_at_least}
        if start_date_at_least is not None:
            update.setdefault("$max", {})["subscription_start_date"] = start_date_at_least
        if end_date_at_least is not None:
            update.setdefault("$max", {})["subscription_end_date"] = end_date_at_least
            if status_if_extended is not None:
                extending = {
                    "_id": oid,
                    "$or": [
                        {"subscription_end_date": None},
                        {"subscription_end_date": {"$lt": end_date_at_least}},
                    ],
                }
                with_status = {**update, "$set": {**update["$set"], "subscription_status": status_if_extended}}
                result = await self.collection.update_one(extending, with_status)
                if result.matched_count:
                    return True
        result = await self.collection.update_one({"_id": oid}, update)
        return result.matched_count > 0

    async def set_pro(self, user_id: str, is_pro: bool, days: Optional[int] = None) -> Optional[UserInDB]:
        """Grant (optionally for `days` days) or revoke Pro for one user."""
        result = await self.collection.find_one_and_update(
            {"_id": self._to_object_id(user_id)},
            {"$set": self._pro_fields(is_pro, days)},
            return_document=True,
        )
        if not result:
            return None
        result["_id"] = str(result["_id"])
        return UserInDB(**result)

    async def set_pro_many(self, user_ids: list[str], is_pro: bool, days: Optional[int] = None) -> int:
        """Grant or revoke Pro for many users at once. Returns how many were updated."""
        if not user_ids:
            return 0
        result = await self.collection.update_many(
            {"_id": {"$in": [self._to_object_id(i) for i in user_ids]}},
            {"$set": self._pro_fields(is_pro, days)},
        )
        return result.modified_count

    async def find_by_emails(self, emails: list[str]) -> list[UserInDB]:
        """Users whose email matches any of `emails` (case-insensitive on the lower-cased form)."""
        wanted = {normalize_email(e) for e in emails if e and e.strip()}
        if not wanted:
            return []
        cursor = self.collection.find({"email": {"$in": list(wanted | {e.strip() for e in emails if e})}})
        users = []
        async for doc in cursor:
            doc["_id"] = str(doc["_id"])
            users.append(UserInDB(**doc))
        return users

    async def admin_update_user(
        self,
        user_id: str,
        is_active: Optional[bool] = None,
        is_pro: Optional[bool] = None,
        full_name: Optional[str] = None,
        email: Optional[str] = None
    ) -> Optional[UserInDB]:
        """
        Admin update of user fields.
        
        Args:
            user_id: User ID to update
            is_active: New active status
            is_pro: New pro status
            full_name: New full name
            email: New email
            
        Returns:
            Updated user or None if not found
        """
        update_fields = {"updated_at": datetime.utcnow()}
        
        if is_active is not None:
            update_fields["is_active"] = is_active
        if is_pro is not None:
            update_fields["is_pro"] = is_pro
        if full_name is not None:
            update_fields["full_name"] = full_name
        if email is not None:
            update_fields["email"] = normalize_email(email)

        result = await self.collection.find_one_and_update(
            {"_id": self._to_object_id(user_id)},
            {"$set": update_fields},
            return_document=True
        )
        
        if not result:
            return None
        
        result["_id"] = str(result["_id"])
        return UserInDB(**result)
