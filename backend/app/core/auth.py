"""
WHAT: Shared-password protection for the API.
WHY: A public deployment must not let strangers read documents or spend the LLM quota.
HOW: A correct password is exchanged for a signed, expiring cookie. Every protected
     route depends on `require_login`.
TRADEOFFS: One password for everyone, no user accounts. The cookie is signed with the
     password, so changing the password logs everyone out and nothing has to be stored.
"""

import hashlib
import hmac
import time

from fastapi import HTTPException, Request

from app.core.config import get_settings

SESSION_COOKIE = "cortex_session"
SESSION_SECONDS = 30 * 24 * 3600


def password_required() -> bool:
    settings = get_settings()
    return bool(settings.APP_PASSWORD) or settings.REQUIRE_PASSWORD


def check_password(candidate: str) -> bool:
    expected = get_settings().APP_PASSWORD
    return bool(expected) and hmac.compare_digest(candidate.encode(), expected.encode())


def _sign(expires: str) -> str:
    key = (get_settings().APP_PASSWORD or "").encode()
    return hmac.new(key, f"session:{expires}".encode(), hashlib.sha256).hexdigest()


def create_session_token() -> str:
    expires = str(int(time.time()) + SESSION_SECONDS)
    return f"{expires}.{_sign(expires)}"


def is_logged_in(request: Request) -> bool:
    if not password_required():
        return True
    # Without a configured password there is no valid signature
    if not get_settings().APP_PASSWORD:
        return False
    expires, _, signature = request.cookies.get(SESSION_COOKIE, "").partition(".")
    if not hmac.compare_digest(signature.encode(), _sign(expires).encode()):
        return False
    return int(expires) > time.time()


async def require_login(request: Request) -> None:
    if not is_logged_in(request):
        raise HTTPException(status_code=401, detail="Please log in.")
