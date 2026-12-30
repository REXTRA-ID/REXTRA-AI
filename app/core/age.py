"""Who may use features that call the AI provider.

Google's Gemini API terms ask for users aged 18 or older (decided 30-12-2026).
The Go backend has the same rule for the CV features: internal/entity/user_age.go.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Literal

AI_MIN_AGE = 18
WIB = timezone(timedelta(hours=7))

AIAccess = Literal["allowed", "birth_date_required", "age_restricted"]


def ai_access(birth_date: date | None, now: datetime | None = None) -> AIAccess:
    if birth_date is None:
        return "birth_date_required"
    today = (now or datetime.now(timezone.utc)).astimezone(WIB).date()
    # As tuples, someone born on 29 February turns 18 on 1 March.
    birthday = (birth_date.year + AI_MIN_AGE, birth_date.month, birth_date.day)
    return "allowed" if birthday <= (today.year, today.month, today.day) else "age_restricted"
