"""Groq -> Ollama fallback: the flag, the Ollama request (context size, fast connect), and the configured model listed first."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import asyncio
import json

import httpx
import pytest

from app import llm
from app.core import settings

MESSAGES = [{"role": "user", "content": "hello"}]


@pytest.fixture(autouse=True)
def ollama_settings(monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama.test:11434")
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "gemma3:4b")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(settings, "GROQ_FALLBACK_MODELS", "")


def install_ollama(monkeypatch, handler):
    """Route every httpx client in llm.py to `handler` (a fake Ollama server) and remember the requests it saw."""
    seen = []

    def wrapped(request):
        seen.append(request)
        return handler(request)

    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(wrapped), **kw))
    return seen


def good_ollama(request):
    if request.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "gemma2:9b"}, {"name": "gemma3:4b"}]})
    return httpx.Response(200, json={"message": {"content": '{"ok": true}'}, "prompt_eval_count": 5, "eval_count": 3, "done_reason": "stop"})


async def groq_down(*args, **kwargs):
    raise llm.GroqAPIError("GroqCloud request failed (500).")


def test_groq_failure_uses_ollama_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_FALLBACK_ENABLED", True)
    monkeypatch.setattr(llm, "groq_chat", groq_down)
    install_ollama(monkeypatch, good_ollama)
    result = asyncio.run(llm.chat(MESSAGES))
    assert result["provider"] == "ollama" and result["model"] == "gemma3:4b"
    assert result["fallback_used"] is True and result["fallback_reason"] == "api_error"


def test_groq_failure_is_raised_when_fallback_disabled(monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_FALLBACK_ENABLED", False)
    monkeypatch.setattr(llm, "groq_chat", groq_down)
    seen = install_ollama(monkeypatch, good_ollama)
    with pytest.raises(RuntimeError):
        asyncio.run(llm.chat(MESSAGES))
    assert seen == []                                   # Ollama was never contacted


def test_auto_fallback_false_never_uses_ollama(monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_FALLBACK_ENABLED", True)
    monkeypatch.setattr(llm, "groq_chat", groq_down)
    seen = install_ollama(monkeypatch, good_ollama)
    with pytest.raises(llm.GroqAPIError):
        asyncio.run(llm.chat(MESSAGES, auto_fallback=False))
    assert seen == []


def test_unreachable_ollama_gives_one_clear_error(monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_FALLBACK_ENABLED", True)
    monkeypatch.setattr(llm, "groq_chat", groq_down)

    def refused(request):
        raise httpx.ConnectError("refused", request=request)

    install_ollama(monkeypatch, refused)
    with pytest.raises(RuntimeError, match="local model is unavailable"):
        asyncio.run(llm.chat(MESSAGES))


def test_ollama_request_carries_context_size_and_keep_alive(monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_NUM_CTX", 4096)
    monkeypatch.setattr(settings, "OLLAMA_KEEP_ALIVE", "10m")
    seen = install_ollama(monkeypatch, good_ollama)
    asyncio.run(llm.ollama_chat(MESSAGES, max_tokens=50, json_mode=True))
    body = json.loads([r for r in seen if r.url.path == "/api/chat"][0].content)
    assert body["options"]["num_ctx"] == 4096 and body["options"]["num_predict"] == 50
    assert body["keep_alive"] == "10m" and body["format"] == "json" and body["stream"] is False


def test_model_not_installed_is_rejected(monkeypatch):
    install_ollama(monkeypatch, good_ollama)
    with pytest.raises(RuntimeError, match="No available Ollama model"):
        asyncio.run(llm.ollama_chat(MESSAGES, selected_model="not-installed:1b"))


def test_connectivity_lists_the_configured_model_first(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    install_ollama(monkeypatch, good_ollama)
    status = asyncio.run(llm.connectivity())
    assert status["fallback"]["models"] == ["gemma3:4b", "gemma2:9b"]
    assert status["active"] == "ollama"
