"""
S-103: Authentication middleware for Aria API.

Two-tier API key authentication:
  - require_api_key: Standard access for all authenticated endpoints
  - require_admin_key: Elevated access for admin/maintenance endpoints

Keys are loaded from environment variables:
  - ARIA_API_KEY: Standard API key
  - ARIA_ADMIN_KEY: Admin API key

Health, docs, and metrics endpoints are exempt from authentication.
"""

import os
import secrets
import logging
import base64
import hashlib
import hmac
import time

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from aria_engine.env import env

_logger = logging.getLogger("aria.auth")

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)
_WS_TOKEN_VERSION = "v1"
_WS_TOKEN_TTL_SECONDS = 60
_used_ws_nonces: set[str] = set()

# Keys loaded from environment at import time
ARIA_API_KEY = os.environ.get("ARIA_API_KEY", "")
ARIA_ADMIN_KEY = os.environ.get("ARIA_ADMIN_KEY", "")

# SEC-03: Enforce non-empty keys in every environment.
_IS_PRODUCTION = env("ARIA_ENV").lower() in ("production", "prod")

if not ARIA_API_KEY:
    _logger.critical("ARIA_API_KEY not set — all API endpoints will reject requests.")
if not ARIA_ADMIN_KEY:
    _logger.critical("ARIA_ADMIN_KEY not set — admin endpoints will reject requests.")


def _same_key(presented: str, key: str) -> bool:
    """Whether a presented key is ``key``, in constant time. A key of any characters is a wrong key, never an error."""
    return secrets.compare_digest(presented.encode(), key.encode())


async def require_api_key(api_key: str = Security(API_KEY_HEADER)) -> str:
    """Require a valid API key for standard endpoints."""
    if not ARIA_API_KEY:
        raise HTTPException(status_code=503, detail="API key not configured on server")
    if not api_key or not _same_key(api_key, ARIA_API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return api_key


async def require_admin_key(api_key: str = Security(API_KEY_HEADER)) -> str:
    """Require the admin API key for privileged endpoints."""
    if not ARIA_ADMIN_KEY:
        raise HTTPException(status_code=503, detail="Admin key not configured on server")
    if not api_key or not _same_key(api_key, ARIA_ADMIN_KEY):
        raise HTTPException(status_code=403, detail="Admin access required")
    return api_key


# The name under which a request that passes is_operator_request() is recorded (who decided).
OPERATOR = "operator"


def is_operator_request(request: Request) -> bool:
    """True when the request comes from the operator's dashboard.

    aria-web adds the admin key as X-Operator-Key on goal mutations; the agent's
    tools only hold the API key. In production nobody is the operator unless an
    admin key is configured.
    """
    if not ARIA_ADMIN_KEY:
        return False
    presented = request.headers.get("X-Operator-Key", "")
    return bool(presented) and _same_key(presented, ARIA_ADMIN_KEY) and _taken_for_the_operator(request)


def _taken_for_the_operator(request: Request) -> bool:
    """Note on the request that its caller was taken for the operator, for the operator log. Always True."""
    state = getattr(request, "state", None)
    if state is not None:
        state.taken_for_operator = True
    return True


def was_taken_for_the_operator(request: Request) -> bool:
    """Whether is_operator_request answered yes for this request, with or without a configured key."""
    return bool(getattr(getattr(request, "state", None), "taken_for_operator", False))


def key_class(request: Request) -> str:
    """The class of the key a request was made with, for the record of who acted (C-9).

    OPERATOR: the dashboard's operator key. "admin": the admin key as API key, as the admin
    routes ask for it. "api": the standard key. "none": no key that this server knows, also
    when none is configured.
    """
    def presents(header: str, key: str) -> bool:
        value = request.headers.get(header, "")
        return bool(key and value) and _same_key(value, key)

    if presents("X-Operator-Key", ARIA_ADMIN_KEY):
        return OPERATOR
    if presents("X-API-Key", ARIA_ADMIN_KEY):
        return "admin"
    return "api" if presents("X-API-Key", ARIA_API_KEY) else "none"


def _b64decode(value: str) -> str:
    padded = value + "=" * ((4 - len(value) % 4) % 4)
    return base64.urlsafe_b64decode(padded.encode()).decode("utf-8")


async def validate_ws_api_key(api_key: str | None, session_id: str | None = None) -> bool:
    """Validate a raw API key or a short-lived dashboard WebSocket token."""
    if not ARIA_API_KEY:
        return False
    if api_key and _same_key(api_key, ARIA_API_KEY):
        return True
    if not api_key:
        return False
    try:
        parts = api_key.split(".")
        if len(parts) != 5 or parts[0] != _WS_TOKEN_VERSION:
            return False
        expires = int(parts[1])
        sid = _b64decode(parts[2])
        nonce = parts[3]
        signature = parts[4]
        if session_id is not None and sid != session_id:
            return False
        if expires < int(time.time()) or expires > int(time.time()) + _WS_TOKEN_TTL_SECONDS:
            return False
        message = ".".join((_WS_TOKEN_VERSION, str(expires), parts[2], nonce)).encode()
        expected = hmac.new(ARIA_API_KEY.encode(), message, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return False
        if nonce in _used_ws_nonces:
            return False
        _used_ws_nonces.add(nonce)
        if len(_used_ws_nonces) > 4096:
            _used_ws_nonces.clear()
        return True
    except (ValueError, UnicodeDecodeError, base64.binascii.Error):
        return False
