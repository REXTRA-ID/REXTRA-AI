"""Error reports to Sentry, only when SENTRY_DSN is set.

Texts here are CVs, test answers, and AI replies. A report therefore holds the
error type and the code path, never the request, variables, or log lines.
"""
import re

import sentry_sdk

from app.core.config import settings

_PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|eyJ[\w-]+\.[\w-]+\.[\w-]*|\+?\d{9,}")
# These put the failing input or the SQL parameters in their message.
_QUOTES_INPUT = ("sqlalchemy", "psycopg2", "pydantic", "pydantic_core", "json", "app")


def _clean(event, hint=None):
    kept = ("event_id", "timestamp", "platform", "level", "release", "environment",
            "exception", "transaction", "sdk", "type", "contexts")
    event = {k: v for k, v in event.items() if k in kept}
    for item in (event.get("exception") or {}).get("values") or []:
        module = (item.get("module") or "").split(".")[0]
        text = "" if module in _QUOTES_INPUT else str(item.get("value") or "")
        item["value"] = _PRIVATE.sub("[disamarkan]", text)[:300]
    return event


def start_monitoring(**extra) -> bool:
    if not settings.SENTRY_DSN:
        return False
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENV,
        release=settings.APP_VERSION,
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "database_query_data": False,
            "stack_frame_variables": False,
            "frame_context_lines": 0,
        },
        max_request_body_size="never",
        auto_enabling_integrations=False,
        max_breadcrumbs=0,
        default_integrations=False,
        before_send=_clean,
        **extra,
    )
    return True


def report(exc: BaseException) -> None:
    """Does nothing while monitoring is off."""
    sentry_sdk.capture_exception(exc)
