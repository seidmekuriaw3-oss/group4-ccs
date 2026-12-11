"""Signed local/demo authentication for the dashboard."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
COOKIE_NAME = "ccs_session"


class AuthError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AuthConfig:
    enabled: bool
    secret: str
    username: str
    password: str
    role: str
    ttl_seconds: int
    cookie_secure: bool
    cookie_samesite: str


@dataclass(frozen=True)
class AuthSession:
    username: str
    role: str
    expires_at: datetime
    token: str


def _boolean(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _positive_integer(value: str | None, default: int) -> int:
    try:
        parsed = int(value or default)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def load_config() -> AuthConfig:
    load_dotenv(_REPOSITORY_ROOT / ".env", override=False)
    enabled = _boolean(os.getenv("DASHBOARD_AUTH_ENABLED"))
    samesite = os.getenv("DASHBOARD_AUTH_COOKIE_SAMESITE", "lax").lower()
    if samesite not in {"lax", "strict", "none"}:
        samesite = "lax"
    return AuthConfig(
        enabled=enabled,
        secret=os.getenv("DASHBOARD_AUTH_SECRET", ""),
        username=os.getenv("DASHBOARD_DEMO_USERNAME", ""),
        password=os.getenv("DASHBOARD_DEMO_PASSWORD", ""),
        role=os.getenv("DASHBOARD_DEMO_ROLE") or "Executive",
        ttl_seconds=_positive_integer(
            os.getenv("DASHBOARD_AUTH_TTL_SECONDS"), 28800
        ),
        cookie_secure=_boolean(os.getenv("DASHBOARD_AUTH_COOKIE_SECURE")),
        cookie_samesite=samesite,
    )


def _require_config(config: AuthConfig) -> None:
    if not config.enabled:
        raise AuthError(
            503,
            "AUTH-DISABLED",
            "Dashboard authentication is not configured",
        )
    if not config.secret or not config.username or not config.password:
        raise AuthError(
            503,
            "AUTH-CONFIG",
            "Dashboard authentication configuration is incomplete",
        )


def _encode(payload: bytes) -> str:
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode((value + padding).encode("ascii"))


def issue_session(config: AuthConfig, username: str) -> AuthSession:
    _require_config(config)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=config.ttl_seconds)
    payload: dict[str, Any] = {
        "sub": username,
        "role": config.role,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    payload_bytes = json.dumps(
        payload, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    encoded_payload = _encode(payload_bytes)
    signature = hmac.new(
        config.secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    token = f"{encoded_payload}.{_encode(signature)}"
    return AuthSession(username, config.role, expires_at, token)


def verify_session(config: AuthConfig, token: str) -> AuthSession:
    _require_config(config)
    try:
        encoded_payload, encoded_signature = token.split(".", 1)
        signature = _decode(encoded_signature)
        expected = hmac.new(
            config.secret.encode("utf-8"),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("invalid signature")
        payload = json.loads(_decode(encoded_payload))
        if not isinstance(payload, dict):
            raise ValueError("invalid payload")
        username = payload.get("sub")
        role = payload.get("role")
        expires = payload.get("exp")
        if not isinstance(username, str) or not isinstance(role, str):
            raise ValueError("invalid subject")
        if not isinstance(expires, (int, float)):
            raise ValueError("invalid expiry")
        if datetime.now(timezone.utc).timestamp() >= expires:
            raise ValueError("expired session")
    except (
        AttributeError,
        binascii.Error,
        ValueError,
        TypeError,
        KeyError,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ):
        raise AuthError(401, "AUTH-INVALID", "Session is invalid or expired") from None
    return AuthSession(
        username,
        role,
        datetime.fromtimestamp(expires, timezone.utc),
        token,
    )


def authenticate(config: AuthConfig, username: str, password: str) -> AuthSession:
    _require_config(config)
    username_matches = hmac.compare_digest(username, config.username)
    password_matches = hmac.compare_digest(password, config.password)
    if not username_matches or not password_matches:
        raise AuthError(401, "AUTH-INVALID", "Username or password is incorrect")
    return issue_session(config, config.username)
