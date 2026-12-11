"""Dashboard login, session, and logout endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from dashboard.backend.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


def _token_from_request(request: Request) -> str | None:
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return request.cookies.get(auth_service.COOKIE_NAME)


@router.post("/login")
def login(payload: LoginRequest, response: Response) -> dict:
    config = auth_service.load_config()
    session = auth_service.authenticate(
        config, payload.username, payload.password
    )
    response.set_cookie(
        auth_service.COOKIE_NAME,
        session.token,
        httponly=True,
        secure=config.cookie_secure,
        samesite=config.cookie_samesite,
        max_age=config.ttl_seconds,
        path="/",
    )
    return {
        "authenticated": True,
        "user": session.username,
        "role": session.role,
        "token": session.token,
        "expires_at": session.expires_at.isoformat().replace("+00:00", "Z"),
    }


@router.get("/me")
def session_state(request: Request) -> dict:
    config = auth_service.load_config()
    if not config.enabled:
        return {"authenticated": False, "auth_enabled": False}
    token = _token_from_request(request)
    if not token:
        return {"authenticated": False, "auth_enabled": True}
    session = auth_service.verify_session(config, token)
    return {
        "authenticated": True,
        "auth_enabled": True,
        "user": session.username,
        "role": session.role,
        "expires_at": session.expires_at.isoformat().replace("+00:00", "Z"),
    }


@router.post("/logout")
def logout(response: Response) -> dict:
    config = auth_service.load_config()
    response.delete_cookie(
        auth_service.COOKIE_NAME,
        httponly=True,
        secure=config.cookie_secure,
        samesite=config.cookie_samesite,
        path="/",
    )
    return {"authenticated": False, "auth_enabled": config.enabled}
