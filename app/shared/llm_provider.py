"""One chat call to the AI provider chosen by AI_PROVIDER in .env.

Callers always get the same LLMResult and LLMProviderError, whichever provider
answers. Nothing here retries: each caller has its own retry rules and time budget.
"""
from dataclasses import dataclass

import httpx

from app.core.config import settings

# These models think before answering and count it toward the output cap.
THINKING_PROVIDERS = {"anthropic", "openai", "gemini"}

_ANTHROPIC_FINISH = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "refusal": "content_filter",
}


@dataclass
class LLMResult:
    content: str
    finish_reason: str
    usage: dict


class LLMProviderError(Exception):
    def __init__(self, reason: str, status_code: int | None = None, timeout: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code
        self.timeout = timeout


async def complete(
    messages: list[dict], *, max_tokens: int, temperature: float, timeout: float,
    title: str, json_object: bool = False, low_effort: bool = False,
) -> LLMResult:
    """`json_object` and `low_effort` matter to OpenRouter only as extra fields;
    the other providers always run at low effort, to bound latency and cost."""
    if settings.AI_PROVIDER == "anthropic":
        return await _anthropic(messages, max_tokens, timeout)

    if settings.AI_PROVIDER == "openai":
        url, key, headers = settings.OPENAI_BASE_URL, settings.OPENAI_API_KEY, {}
        # No temperature: GPT-6 models reject sampling fields while reasoning.
        body = {
            "model": settings.OPENAI_MODEL,
            "messages": messages,
            "max_completion_tokens": max_tokens,
            "reasoning_effort": "low",
        }
    elif settings.AI_PROVIDER == "gemini":
        url, key, headers = settings.GEMINI_BASE_URL, settings.GEMINI_API_KEY, {}
        # No temperature: Google deprecated it and newer Gemini models may refuse it.
        body = {
            "model": settings.GEMINI_MODEL,
            "messages": messages,
            "max_tokens": max_tokens,
            "reasoning_effort": "low",
        }
    else:
        url, key = settings.OPENROUTER_BASE_URL, settings.OPENROUTER_API_KEY
        headers = {"HTTP-Referer": "http://localhost:8000", "X-Title": title}
        body = {
            "model": settings.OPENROUTER_MODEL,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if low_effort:
            body |= {"reasoning": {"effort": "low"}, "usage": {"include": True}}
    if json_object:
        body["response_format"] = {"type": "json_object"}
    return await _chat_completions(url, key, headers, body, timeout)


async def _chat_completions(url: str, key: str | None, headers: dict, body: dict, timeout: float) -> LLMResult:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{url}/chat/completions", headers={"Authorization": f"Bearer {key}", **headers}, json=body,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        raise LLMProviderError(type(exc).__name__, status_code=exc.response.status_code) from exc
    except httpx.TimeoutException as exc:
        raise LLMProviderError(type(exc).__name__, timeout=True) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise LLMProviderError(type(exc).__name__) from exc

    try:
        choice = data["choices"][0]
        return LLMResult(
            choice["message"]["content"] or "", choice.get("finish_reason") or "", data.get("usage") or {},
        )
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMProviderError("malformed response") from exc


async def _anthropic(messages: list[dict], max_tokens: int, timeout: float) -> LLMResult:
    # Imported here so an image built before this dependency still runs the other providers.
    import anthropic

    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    request = {
        "model": settings.ANTHROPIC_MODEL,
        "max_tokens": max_tokens,
        "messages": [m for m in messages if m["role"] != "system"],
        # No temperature: current Claude models reject it. Effort needs Claude 4.6 or later.
        "output_config": {"effort": "low"},
    }
    if system:
        request["system"] = system
    try:
        async with anthropic.AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY, base_url=settings.ANTHROPIC_BASE_URL,
            timeout=timeout, max_retries=0,
        ) as client:
            message = await client.messages.create(**request)
    except anthropic.APITimeoutError as exc:
        raise LLMProviderError(type(exc).__name__, timeout=True) from exc
    except anthropic.APIStatusError as exc:
        raise LLMProviderError(type(exc).__name__, status_code=exc.status_code) from exc
    except anthropic.AnthropicError as exc:
        raise LLMProviderError(type(exc).__name__) from exc

    # A thinking block can come first, so pick text by type and not by position.
    content = "".join(block.text for block in message.content if block.type == "text")
    stop = message.stop_reason or ""
    return LLMResult(content, _ANTHROPIC_FINISH.get(stop, stop), {
        "prompt_tokens": message.usage.input_tokens,
        "completion_tokens": message.usage.output_tokens,
    })
