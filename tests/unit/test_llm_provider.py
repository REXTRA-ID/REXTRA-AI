"""The AI provider is chosen in .env. Requests go to a local HTTP server, so
these tests see the exact body each provider receives, without a real call."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import ValidationError

from app.api.v1.features.cv.llm import LLMError, get_llm
from app.core.config import Settings, settings
from app.shared.ai_client import GeminiFlashClient

MESSAGES = [
    {"role": "system", "content": "Return one JSON object."},
    {"role": "user", "content": "data"},
]
CHAT_REPLY = {
    "choices": [{"message": {"content": '{"ok": 1}'}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 7, "completion_tokens": 3},
}


def claude_reply(stop_reason="end_turn", text='{"ok": 1}'):
    content = [{"type": "thinking", "thinking": "", "signature": "s"}]
    if text:
        content.append({"type": "text", "text": text})
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {
            "input_tokens": 7, "output_tokens": 3,
            "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
        },
    }


class Provider:
    """A server that answers with the queued (status, body) pairs; the last repeats."""

    def __init__(self):
        self.replies, self.requests, self.delay = [], [], 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, dict(self.headers.items()), body))
                time.sleep(outer.delay)
                status, reply = outer.replies.pop(0) if len(outer.replies) > 1 else outer.replies[0]
                data = json.dumps(reply).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except BrokenPipeError:
                    pass

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()


@pytest.fixture
def provider(monkeypatch):
    p = Provider()
    monkeypatch.setattr(settings, "OPENROUTER_BASE_URL", p.url)
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", p.url)
    monkeypatch.setattr(settings, "ANTHROPIC_BASE_URL", p.url)
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", p.url, raising=False)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "key-gemini", raising=False)
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "key-openrouter")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "key-openai")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "key-anthropic")

    def use(name, *replies):
        monkeypatch.setattr(settings, "AI_PROVIDER", name)
        p.replies = list(replies)
        return p

    yield use
    p.server.shutdown()
    p.server.server_close()


@pytest.fixture
def no_wait(monkeypatch):
    async def skip(_seconds):
        return None

    monkeypatch.setattr("app.shared.ai_client.asyncio.sleep", skip)


# --- the CV features ---

async def test_openrouter_request_is_unchanged(provider):
    p = provider("openrouter", (200, CHAT_REPLY))
    result = await get_llm()(MESSAGES, 5)
    path, headers, body = p.requests[0]
    assert path == "/chat/completions"
    assert headers["Authorization"] == "Bearer key-openrouter"
    assert body == {
        "model": settings.OPENROUTER_MODEL, "messages": MESSAGES, "max_tokens": 8000, "temperature": 0.3,
        "response_format": {"type": "json_object"}, "reasoning": {"effort": "low"}, "usage": {"include": True},
    }
    assert (result.content, result.finish_reason) == ('{"ok": 1}', "stop")
    assert result.usage == CHAT_REPLY["usage"]


async def test_openai_request_uses_its_own_field_names(provider):
    p = provider("openai", (200, CHAT_REPLY))
    result = await get_llm()(MESSAGES, 5)
    path, headers, body = p.requests[0]
    assert path == "/chat/completions"
    assert headers["Authorization"] == "Bearer key-openai"
    # GPT-6 rejects max_tokens and sampling fields; OpenRouter's own fields are unknown to it.
    assert body == {
        "model": settings.OPENAI_MODEL, "messages": MESSAGES, "max_completion_tokens": 8000,
        "response_format": {"type": "json_object"}, "reasoning_effort": "low",
    }
    assert result.content == '{"ok": 1}'


async def test_gemini_request_goes_straight_to_google(provider):
    p = provider("gemini", (200, CHAT_REPLY))
    result = await get_llm()(MESSAGES, 5)
    path, headers, body = p.requests[0]
    assert path == "/chat/completions"
    assert headers["Authorization"] == "Bearer key-gemini"
    assert body == {
        "model": settings.GEMINI_MODEL, "messages": MESSAGES, "max_tokens": 8000,
        "response_format": {"type": "json_object"}, "reasoning_effort": "low",
    }
    assert result.content == '{"ok": 1}'


async def test_kenali_diri_leaves_gemini_room_for_thinking(provider):
    p = provider("gemini", (200, CHAT_REPLY))
    await GeminiFlashClient().chat_completion(MESSAGES, max_tokens=1000)
    assert p.requests[0][2]["max_tokens"] == 3000


async def test_anthropic_request_and_answer(provider):
    p = provider("anthropic", (200, claude_reply()))
    result = await get_llm()(MESSAGES, 5)
    path, headers, body = p.requests[0]
    assert path == "/v1/messages"
    assert headers["Authorization"] == "Bearer key-anthropic"
    assert body == {
        "model": settings.ANTHROPIC_MODEL, "max_tokens": 8000, "output_config": {"effort": "low"},
        "system": "Return one JSON object.", "messages": [{"role": "user", "content": "data"}],
    }
    assert (result.content, result.finish_reason) == ('{"ok": 1}', "stop")
    assert (result.usage["prompt_tokens"], result.usage["completion_tokens"]) == (7, 3)


@pytest.mark.parametrize("stop_reason, finish", [("max_tokens", "length"), ("refusal", "content_filter")])
async def test_anthropic_stop_reasons_use_the_shared_names(provider, stop_reason, finish):
    provider("anthropic", (200, claude_reply(stop_reason, text="")))
    result = await get_llm()(MESSAGES, 5)
    assert (result.content, result.finish_reason) == ("", finish)


@pytest.mark.parametrize("name", ["openrouter", "openai", "anthropic", "gemini"])
@pytest.mark.parametrize("status", [402, 429, 500])
async def test_cv_call_fails_once_without_hidden_retries(provider, name, status):
    p = provider(name, (status, {"error": {"type": "x", "message": "x"}}))
    with pytest.raises(LLMError):
        await get_llm()(MESSAGES, 5)
    assert len(p.requests) == 1


@pytest.mark.parametrize("name", ["openrouter", "openai", "anthropic", "gemini"])
async def test_cv_call_stops_at_its_timeout(provider, name):
    p = provider(name, (200, CHAT_REPLY))
    p.delay = 1
    with pytest.raises(LLMError):
        await get_llm()(MESSAGES, 0.2)
    assert len(p.requests) == 1


@pytest.mark.parametrize("name", ["openrouter", "openai", "gemini"])
async def test_malformed_answer_is_an_llm_error(provider, name):
    provider(name, (200, {"choices": []}))
    with pytest.raises(LLMError):
        await get_llm()(MESSAGES, 5)


# --- Kenali Diri ---

async def test_kenali_diri_openrouter_request_is_unchanged(provider):
    p = provider("openrouter", (200, CHAT_REPLY))
    assert await GeminiFlashClient().chat_completion(MESSAGES, max_tokens=1000, temperature=0.1) == '{"ok": 1}'
    assert p.requests[0][2] == {
        "model": settings.OPENROUTER_MODEL, "messages": MESSAGES, "max_tokens": 1000, "temperature": 0.1,
    }


async def test_kenali_diri_leaves_room_for_thinking(provider):
    """Thinking counts toward the cap on these models, and callers size it for the answer alone."""
    p = provider("anthropic", (200, claude_reply()))
    assert await GeminiFlashClient().chat_completion(MESSAGES, max_tokens=1000) == '{"ok": 1}'
    assert p.requests[0][2]["max_tokens"] == 3000
    p = provider("openai", (200, CHAT_REPLY))
    assert await GeminiFlashClient().chat_completion(MESSAGES, max_tokens=1000) == '{"ok": 1}'
    assert p.requests[1][2]["max_completion_tokens"] == 3000
    assert "response_format" not in p.requests[1][2]


@pytest.mark.parametrize("name, reply", [
    ("openrouter", CHAT_REPLY), ("openai", CHAT_REPLY), ("gemini", CHAT_REPLY), ("anthropic", claude_reply()),
])
async def test_kenali_diri_retries_a_rate_limit(provider, no_wait, name, reply):
    p = provider(name, (429, {"error": {"type": "x", "message": "x"}}), (200, reply))
    assert await GeminiFlashClient().chat_completion(MESSAGES) == '{"ok": 1}'
    assert len(p.requests) == 2


@pytest.mark.parametrize("name", ["openrouter", "openai", "anthropic", "gemini"])
async def test_kenali_diri_does_not_retry_an_empty_balance(provider, no_wait, name):
    p = provider(name, (402, {"error": {"type": "x", "message": "x"}}))
    with pytest.raises(Exception, match="AI request failed"):
        await GeminiFlashClient().chat_completion(MESSAGES)
    assert len(p.requests) == 1


async def test_kenali_diri_treats_a_refusal_as_a_failure(provider):
    provider("anthropic", (200, claude_reply("refusal", text="")))
    with pytest.raises(Exception, match="AI request failed"):
        await GeminiFlashClient().chat_completion(MESSAGES)


# --- .env ---

BASE = dict(
    APP_NAME="t", APP_VERSION="0", DATABASE_URL="x", REDIS_URL="x", CELERY_BROKER_URL="x",
    SECRET_KEY="x", JWT_SECRET="x",
)
AI_VARS = [
    "AI_PROVIDER", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENAI_API_KEY", "OPENAI_MODEL",
    "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "GEMINI_API_KEY", "GEMINI_MODEL",
]


@pytest.fixture
def clean_env(monkeypatch):
    for name in AI_VARS:
        monkeypatch.delenv(name, raising=False)


def test_openrouter_stays_the_default(clean_env):
    s = Settings(_env_file=None, OPENROUTER_API_KEY="k", **BASE)
    assert (s.AI_PROVIDER, s.ai_model) == ("openrouter", "google/gemini-3-flash-preview")


@pytest.mark.parametrize("name, key, model", [
    ("anthropic", "ANTHROPIC_API_KEY", "claude-haiku-5-5"), ("openai", "OPENAI_API_KEY", "gpt-6-luna"),
    ("gemini", "GEMINI_API_KEY", "gemini-3-flash-preview"),
])
def test_other_providers_need_only_their_own_key(clean_env, name, key, model):
    s = Settings(_env_file=None, AI_PROVIDER=name, **{key: "k"}, **BASE)
    assert s.ai_model == model


@pytest.mark.parametrize("name, key", [
    ("openrouter", "OPENROUTER_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY"),
    ("gemini", "GEMINI_API_KEY"),
])
def test_a_missing_key_stops_the_start_and_is_named(clean_env, name, key):
    with pytest.raises(ValidationError, match=key):
        Settings(_env_file=None, AI_PROVIDER=name, **BASE)


def test_an_unknown_provider_stops_the_start(clean_env):
    with pytest.raises(ValidationError, match="AI_PROVIDER"):
        Settings(_env_file=None, AI_PROVIDER="bard", OPENROUTER_API_KEY="k", **BASE)


@pytest.mark.parametrize("given, used", [
    ("postgresql://u:p@db/x", "postgresql+psycopg2://u:p@db/x"),
    ("postgres://u:p@db/x", "postgresql+psycopg2://u:p@db/x"),
    ("postgresql+psycopg2://u:p@/x?host=/cloudsql/a", "postgresql+psycopg2://u:p@/x?host=/cloudsql/a"),
])
def test_database_address_names_the_installed_driver(clean_env, given, used):
    s = Settings(_env_file=None, OPENROUTER_API_KEY="k", **{**BASE, "DATABASE_URL": given})
    assert s.DATABASE_URL == used
