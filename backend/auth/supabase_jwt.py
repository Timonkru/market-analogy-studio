"""
Supabase JWT verification for FastAPI.
Verifies the access token and checks subscription tier.
"""

import os
import logging
from dataclasses import dataclass

import httpx
from jose import jwt, JWTError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

logger = logging.getLogger(__name__)

# auto_error=False: ohne Authorization-Header entscheidet verify_supabase_jwt
# (Dev-/Desktop-Modus ohne JWT-Secret = lokaler Vollzugriff) statt eines
# pauschalen 401 durch FastAPI. Fix 2026-07-19: vorher blockte HTTPBearer()
# JEDEN Request ohne Header, bevor der dokumentierte Dev-Bypass laufen konnte.
security = HTTPBearer(auto_error=False)

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")

# Tier hierarchy for access checks
TIER_LEVELS = {"starter": 1, "pro": 2, "elite": 3}


@dataclass
class AuthUser:
    user_id: str
    email: str | None = None
    tier: str | None = None  # None = no subscription


def has_access_to_tier(user_tier: str | None, required_tier: str) -> bool:
    """Check if user tier meets the required tier level."""
    if user_tier is None:
        return False
    user_level = TIER_LEVELS.get(user_tier, 0)
    required_level = TIER_LEVELS.get(required_tier, 0)
    return user_level >= required_level


async def verify_supabase_jwt(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> AuthUser:
    """
    Verify the Supabase JWT and return user info.
    Does NOT check subscription tier — use require_pro_access for that.
    In dev/desktop mode (no JWT_SECRET set): skip verification, grant pro access.
    """
    # --- Dev/Desktop mode: no JWT secret → skip auth, grant pro ---
    if not SUPABASE_JWT_SECRET:
        logger.info("DEV MODE: No JWT secret configured — granting pro access")
        return AuthUser(user_id="dev-user", email="dev@local", tier="pro")

    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    token = credentials.credentials

    try:
        payload = jwt.decode(
            token,
            SUPABASE_JWT_SECRET,
            algorithms=["HS256"],
            audience="authenticated",
        )
    except JWTError as e:
        logger.warning(f"JWT verification failed: {e}")
        raise HTTPException(401, "Invalid or expired token")

    user_id = payload.get("sub")
    email = payload.get("email")

    if not user_id:
        raise HTTPException(401, "Token missing user ID")

    # Fetch subscription tier from Supabase
    tier = await _fetch_subscription_tier(user_id)

    return AuthUser(user_id=user_id, email=email, tier=tier)


async def _fetch_subscription_tier(user_id: str) -> str | None:
    """Query Supabase for the user's active subscription tier."""
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        logger.warning("Supabase not configured — skipping subscription check")
        return "pro"  # Default to pro for local dev

    url = (
        f"{SUPABASE_URL}/rest/v1/subscriptions"
        f"?user_id=eq.{user_id}"
        f"&status=in.(active,trialing)"
        f"&select=tier"
        f"&limit=1"
    )
    headers = {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
    }

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=headers, timeout=5.0)
            if resp.status_code == 200:
                data = resp.json()
                if data and len(data) > 0:
                    return data[0].get("tier")
            return None
    except Exception as e:
        logger.error(f"Subscription check failed: {e}")
        return None


async def require_pro_access(
    user: AuthUser = Depends(verify_supabase_jwt),
) -> AuthUser:
    """Dependency: require Pro or Elite subscription."""
    if not has_access_to_tier(user.tier, "pro"):
        raise HTTPException(403, "Pro subscription required to access the Engine")
    return user
