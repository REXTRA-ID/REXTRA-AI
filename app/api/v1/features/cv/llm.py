"""One OpenRouter chat call for CV drafts, with the limits a draft needs.

The shared GeminiFlashClient caps output at 2000 tokens, retries timeouts up
to 3 times and ignores finish_reason; a 2-page CV in JSON plus the model's
reasoning does not fit that, so drafts use this call instead.
"""
from dataclasses import dataclass
from typing import Awaitable, Callable

import httpx
import structlog

from app.core.config import settings
from app.core.metrics import ai_request_counter

logger = structlog.get_logger()

MAX_OUTPUT_TOKENS = 8000


@dataclass
class LLMResult:
    content: str
    finish_reason: str
    usage: dict


class LLMError(Exception):
    pass


LLM = Callable[[list[dict], float], Awaitable[LLMResult]]


async def openrouter_json(messages: list[dict], timeout: float) -> LLMResult:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{settings.OPENROUTER_BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
                    "Content-Type": "application/json",
                    "X-Title": "REXTRA CV Generator",
                },
                json={
                    "model": settings.OPENROUTER_MODEL,
                    "messages": messages,
                    "max_tokens": MAX_OUTPUT_TOKENS,
                    "temperature": 0.3,
                    "response_format": {"type": "json_object"},
                    # Bounded thinking keeps latency and cost near the plan's estimate.
                    "reasoning": {"effort": "low"},
                    "usage": {"include": True},
                },
            )
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        ai_request_counter.labels(dimension="cv_draft", status="failed").inc()
        # The status tells an empty OpenRouter balance (402) from an outage.
        code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning("cv_draft_llm_error", error=type(exc).__name__, status_code=code)
        raise LLMError(type(exc).__name__) from exc

    try:
        choice = data["choices"][0]
        content = choice["message"]["content"] or ""
        finish = choice.get("finish_reason") or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("malformed response") from exc
    ai_request_counter.labels(dimension="cv_draft", status="success").inc()
    return LLMResult(content, finish, data.get("usage") or {})


def get_llm() -> LLM:
    return openrouter_json
