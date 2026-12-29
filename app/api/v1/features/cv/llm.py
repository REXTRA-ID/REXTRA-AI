"""One AI call for the CV features, with the limits a draft needs.

The shared GeminiFlashClient retries timeouts up to 3 times and ignores
finish_reason; a 2-page CV in JSON plus the model's reasoning does not fit
that, so the CV features use this call instead.
"""
from typing import Awaitable, Callable

import structlog

from app.core.config import settings
from app.core.metrics import ai_request_counter
from app.shared.llm_provider import LLMProviderError, LLMResult, complete

logger = structlog.get_logger()

MAX_OUTPUT_TOKENS = 8000


class LLMError(Exception):
    pass


LLM = Callable[[list[dict], float], Awaitable[LLMResult]]


async def provider_json(messages: list[dict], timeout: float) -> LLMResult:
    try:
        result = await complete(
            messages, max_tokens=MAX_OUTPUT_TOKENS, temperature=0.3, timeout=timeout,
            title="REXTRA CV Generator", json_object=True, low_effort=True,
        )
    except LLMProviderError as exc:
        ai_request_counter.labels(dimension="cv_draft", status="failed").inc()
        # The status tells an empty balance (402 on OpenRouter) from an outage.
        logger.warning(
            "cv_draft_llm_error", provider=settings.AI_PROVIDER, error=exc.reason, status_code=exc.status_code,
        )
        raise LLMError(exc.reason) from exc
    ai_request_counter.labels(dimension="cv_draft", status="success").inc()
    return result


def get_llm() -> LLM:
    return provider_json
