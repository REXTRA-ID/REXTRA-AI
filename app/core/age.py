"""Who may use features that call the AI provider.

Google's Gemini API terms ask for users aged 18 or older (decided 30-12-2026).
The user must also have agreed to the use of AI in the app.
The Go backend has the same rules for the CV features: internal/entity/user_age.go.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Literal

AI_MIN_AGE = 18
WIB = timezone(timedelta(hours=7))

AIAccess = Literal["allowed", "birth_date_required", "age_restricted", "consent_required"]


def ai_access(birth_date: date | None, consent_at: datetime | None, now: datetime | None = None) -> AIAccess:
    if birth_date is None:
        return "birth_date_required"
    today = (now or datetime.now(timezone.utc)).astimezone(WIB).date()
    # As tuples, someone born on 29 February turns 18 on 1 March.
    birthday = (birth_date.year + AI_MIN_AGE, birth_date.month, birth_date.day)
    if birthday > (today.year, today.month, today.day):
        return "age_restricted"
    return "allowed" if consent_at else "consent_required"
