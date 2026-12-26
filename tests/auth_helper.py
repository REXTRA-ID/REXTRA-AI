"""Build Authorization headers the way the Golang backend's login tokens look."""
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings


def bearer_headers(user_id: str, **extra_claims) -> dict:
    claims = {
        "user_id": user_id,
        "purpose": "access",
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        **extra_claims,
    }
    token = jwt.encode(claims, settings.JWT_SECRET, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}
