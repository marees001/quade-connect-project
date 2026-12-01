import os
from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.security import decode_access_token

_TESTING = os.getenv("TESTING", "").lower() in ("1", "true", "yes")


def get_user_or_ip_key(request: Request) -> str:
    """Rate-limit key using authenticated JWT subject when present, otherwise client IP."""
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        payload = decode_access_token(token)
        if payload and payload.get("sub"):
            return f"user:{payload['sub']}"
    return get_remote_address(request)


limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["100/minute"],
    enabled=not _TESTING,
)
