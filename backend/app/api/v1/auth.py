"""
WHAT: Login, logout and session status endpoints.
WHY: Lets the frontend exchange the shared password for a session cookie.
WHERE: backend/app/api/v1/auth.py
"""

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.core.auth import (
    SESSION_COOKIE,
    SESSION_SECONDS,
    check_password,
    create_session_token,
    is_logged_in,
    password_required,
)
from app.core.config import get_settings
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


class SessionStatus(BaseModel):
    authenticated: bool
    password_required: bool


@router.get("/session", response_model=ApiResponse[SessionStatus])
async def get_session_status(request: Request):
    """Tell the frontend whether to show the login form."""
    return ApiResponse.ok(
        SessionStatus(
            authenticated=is_logged_in(request), password_required=password_required()
        )
    )


@router.post("/login", response_model=ApiResponse[SessionStatus])
async def login(body: LoginRequest, response: Response):
    """Set the session cookie if the password is correct."""
    settings = get_settings()
    if password_required() and not settings.APP_PASSWORD:
        raise HTTPException(
            status_code=503,
            detail="No password has been set up. Add APP_PASSWORD to the server settings.",
        )
    if password_required():
        if not check_password(body.password):
            raise HTTPException(status_code=401, detail="Wrong password.")
        response.set_cookie(
            SESSION_COOKIE,
            create_session_token(),
            max_age=SESSION_SECONDS,
            path="/api",
            httponly=True,
            samesite="lax",
            secure=settings.ENVIRONMENT == "production",
        )
    return ApiResponse.ok(
        SessionStatus(authenticated=True, password_required=password_required())
    )


@router.post("/logout", response_model=ApiResponse[SessionStatus])
async def logout(response: Response):
    """Remove the session cookie."""
    response.delete_cookie(SESSION_COOKIE, path="/api")
    return ApiResponse.ok(
        SessionStatus(
            authenticated=not password_required(), password_required=password_required()
        )
    )
