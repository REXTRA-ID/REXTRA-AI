"""422 responses in the same {"detail": [...]} shape FastAPI uses, made safe to serialize."""
import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

_PYDANTIC_PREFIXES = ("Value error, ", "Assertion failed, ")


def _clean(msg: str) -> str:
    for prefix in _PYDANTIC_PREFIXES:
        if msg.startswith(prefix):
            return msg[len(prefix):]
    return msg


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # exc.errors() can carry the raised exception object in "ctx", which is
    # not JSON; keep only location and message.
    detail = [
        {"loc": [str(part) for part in err.get("loc", ())], "msg": _clean(str(err.get("msg", "")))}
        for err in exc.errors()
    ]
    logger.error("Validation error: %s", detail)
    return JSONResponse(status_code=422, content={"detail": detail})
