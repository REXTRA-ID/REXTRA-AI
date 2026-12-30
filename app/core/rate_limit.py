import os
from fastapi import HTTPException
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.api.v1.dependencies.auth import decode_access_token

REDIS_URL = os.environ.get("REDIS_URL", "")
if REDIS_URL:
    # Use database 3 for rate limiting to avoid conflicts
    rate_limit_storage = REDIS_URL.replace("/0", "/3") if "/0" in REDIS_URL else f"{REDIS_URL}/3"
else:
    rate_limit_storage = "memory://"


def rate_limit_key(request) -> str:
    """Count requests per user when the Bearer token is valid, otherwise per IP.

    All mobile traffic reaches this service through the Go backend, so keying
    by IP alone would put every user in one bucket.
    """
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "bearer" and token:
        try:
            return f"user:{decode_access_token(token)}"
        except HTTPException:
            pass
    return get_remote_address(request)


limiter = Limiter(
    key_func=rate_limit_key,
    default_limits=["100/minute"],
    storage_uri=rate_limit_storage
)

def rate_limit_exceeded_handler(request, exc):
    return {
        "error": "rate_limit_exceeded",
        "message": "Too many requests. Please try again later."
    }
