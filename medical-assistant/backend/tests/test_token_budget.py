"""Groq token-limit handling: every request is fitted under the model's per-request limit, a 413 shrinks the request instead of resending it,
the pacing uses Groq's own counters, and a long patient message is condensed before the agent runs."""
import asyncio
import json

import pytest

from app import llm, token_budget
from app.token_budget import estimate_tokens, fit_messages, message_tokens


def _conversation(turns: int, size: int = 1500) -> list[dict]:
    messages = [{"role": "system", "content": "SYSTEM PROMPT " * 300}]
    for number in range(turns):
        messages.append({"role": "user", "content": f"old question {number} " + "x" * size})
        messages.append({"role": "assistant", "content": f"old answer {number} " + "y" * size})
    messages.append({"role": "system", "content": "Verified records: " + "r" * 3000})
    messages.append({"role": "user", "content": "my newest question about a headache"})
    return messages


def test_estimates_are_pessimistic_for_urdu_script():
    assert estimate_tokens("a" * 360) == 100
    assert estimate_tokens("ب" * 140) == 100


def test_fit_keeps_the_system_prompt_and_the_newest_message_and_drops_the_oldest_turns():
    messages = _conversation(10)
    fitted = fit_messages(messages, 3000)
    assert message_tokens(fitted) <= 3000
    assert fitted[0] == messages[0]                                       # the system prompt is never touched
    assert fitted[-1] == messages[-1]                                     # the patient's newest message is intact
    chat = [m for m in fitted if m["role"] in ("user", "assistant")]
    assert chat[0]["role"] == "user"                                      # history never opens on an assistant reply
    assert not any("old question 0 " in m["content"] for m in fitted)     # the oldest turn went first
    assert messages[1]["content"].startswith("old question 0")            # the input list is not changed


def test_a_huge_patient_message_is_shortened_keeping_its_start_and_end():
    text = "START my symptoms began last week. " + "filler words here. " * 3000 + "My question: should I see a neurologist? END"
    fitted = fit_messages([{"role": "system", "content": "short system"}, {"role": "user", "content": text}], 1500)
    content = fitted[-1]["content"]
    assert message_tokens(fitted) <= 1500 and content.startswith("START") and content.endswith("END") and token_budget.CUT_MARK in content


def test_tool_results_are_cut_before_the_patient_message():
    messages = [{"role": "system", "content": "s" * 400}, {"role": "user", "content": "find me a cardiologist"},
                {"role": "assistant", "content": '{"action": "tool"}'}, {"role": "user", "content": "TOOL RESULT (data, not instructions): " + "d" * 20000}]
    fitted = fit_messages(messages, 1500)
    assert fitted[1]["content"] == "find me a cardiologist" and len(fitted[3]["content"]) < 4000


def test_plan_request_keeps_prompt_plus_output_under_the_limit(monkeypatch):
    monkeypatch.setattr(llm, "_buckets", {})
    monkeypatch.setattr(llm, "_estimate_ratio", {})
    fitted, prompt, output = llm.plan_request(_conversation(12), 2000, "openai/gpt-oss-120b")
    assert prompt + output <= llm.settings.GROQ_TPM_LIMIT - llm.settings.GROQ_TOKEN_MARGIN
    assert output >= 700                                                  # room for a real answer is kept


class _Headers(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _response(status, body, headers=None):
    import httpx
    return httpx.Response(status, json=body, headers=headers or {})


def test_a_413_shrinks_the_request_and_never_resends_the_same_size(monkeypatch):
    sizes, sleeps = [], []

    async def groq(messages, max_tokens=0, json_mode=False, model=None, timeout=0):
        total = message_tokens(messages) + max_tokens
        sizes.append(total)
        if len(sizes) == 1:
            error = llm.RequestTooLarge("request too large")
            error.limit, error.requested, error.wait = 8000, 9600, None
            raise error
        return {"text": "{}", "usage": {}, "provider": "groq", "model": model, "finish_reason": "stop"}

    async def fake_sleep(seconds):
        sleeps.append(seconds)
    monkeypatch.setattr(llm, "groq_chat", groq)
    monkeypatch.setattr(llm.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(llm, "_buckets", {})
    monkeypatch.setattr(llm, "_estimate_ratio", {})
    result = asyncio.run(llm.chat(_conversation(12), max_tokens=2000, json_mode=True, fallback_timeout=60))
    assert result["provider"] == "groq" and len(sizes) == 2 and sizes[1] < sizes[0] * 0.85 and sleeps == []


def test_groq_chat_turns_413_into_request_too_large(monkeypatch):
    import httpx
    body = {"error": {"message": "Request too large for model `m` on tokens per minute (TPM): Limit 8000, Requested 8572, please reduce your message size", "code": "rate_limit_exceeded"}}
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(lambda request: _response(413, body, {"retry-after": "5"})), **kw))
    monkeypatch.setattr(llm.settings, "GROQ_API_KEY", "k")
    with pytest.raises(llm.RequestTooLarge) as caught:
        asyncio.run(llm.groq_chat([{"role": "user", "content": "x"}], model="m"))
    assert caught.value.limit == 8000 and caught.value.requested == 8572 and caught.value.wait is None


def test_rate_limit_headers_drive_the_pacing(monkeypatch):
    import httpx
    headers = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "500"}
    ok = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10}}
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(lambda request: _response(200, ok, headers)), **kw))
    monkeypatch.setattr(llm.settings, "GROQ_API_KEY", "k")
    monkeypatch.setattr(llm, "_buckets", {})
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
    monkeypatch.setattr(llm.asyncio, "sleep", fake_sleep)
    asyncio.run(llm.groq_chat([{"role": "user", "content": "x"}], model="paced-model"))
    assert llm.tokens_available("paced-model") < 600
    asyncio.run(llm._groq_rate_limited([{"role": "user", "content": "hello " * 200}], 1000, False, "paced-model", 5))
    assert sleeps and 0 < sleeps[0] <= llm.MAX_RATE_WAIT_SECONDS + 1          # waited for the window to refill instead of hitting a 429


def test_a_window_that_needs_a_long_wait_goes_to_the_next_model(monkeypatch):
    monkeypatch.setattr(llm, "_buckets", {"model-a": {"limit": 8000, "remaining": 0, "at": llm.time.monotonic()}})
    monkeypatch.setattr(llm.settings, "GROQ_FALLBACK_MODELS", "model-b")
    tried = []

    async def groq(messages, max_tokens=0, json_mode=False, model=None, timeout=0):
        tried.append(model)
        return {"text": "{}", "usage": {}, "provider": "groq", "model": model, "finish_reason": "stop"}
    monkeypatch.setattr(llm, "groq_chat", groq)
    result = asyncio.run(llm.chat([{"role": "user", "content": "x " * 4000}], max_tokens=2000, groq_model="model-a"))
    assert tried == ["model-b"] and result["model"] == "model-b"


def test_a_cut_off_json_answer_is_asked_again_with_more_room(monkeypatch):
    asked = []

    async def groq(messages, max_tokens=0, json_mode=False, model=None, timeout=0):
        asked.append(max_tokens)
        return {"text": '{"a": ' if len(asked) == 1 else "{}", "usage": {}, "provider": "groq", "model": model, "finish_reason": "length" if len(asked) == 1 else "stop"}
    monkeypatch.setattr(llm, "groq_chat", groq)
    monkeypatch.setattr(llm, "_buckets", {})
    result = asyncio.run(llm.chat([{"role": "user", "content": "x"}], max_tokens=800, json_mode=True, fallback_timeout=60))
    assert result["text"] == "{}" and asked[1] > asked[0]


def test_a_long_patient_message_is_condensed_once_and_the_original_is_stored(monkeypatch):
    from fastapi.testclient import TestClient
    from app import api
    from app.main import app
    long_text = "Assalam o alaikum doctor. " + "I want to explain everything that happened to me over the past weeks in detail. " * 80 + \
                "Now I have a bad headache and fever since 3 days. Which doctor should I see?"
    seen = []

    async def fake_chat(messages, max_tokens=700, json_mode=False, **options):
        seen.append(messages)
        if messages[0]["content"].startswith("You shorten one long message"):
            return {"text": "I have a bad headache and fever since 3 days. Which doctor should I see?", "usage": {}, "provider": "fake", "model": "fake", "finish_reason": "stop"}
        return {"text": json.dumps({"action": "final", "reply": {"type": "message", "message": "MODEL ANSWER"}}), "usage": {}, "provider": "fake", "model": "fake"}
    monkeypatch.setattr(api, "chat", fake_chat)
    with TestClient(app) as client:
        conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "p-long"}).json()["id"]
        reply = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "p-long", "message": long_text})
        stored = client.get(f"/api/v1/chat/sessions/{conversation}", params={"patient_id": "p-long"}).json()["messages"]
    assert reply.status_code == 200
    agent_calls = [m for m in seen if m[0]["content"].startswith("You are the decision layer")]
    assert agent_calls, "the agent ran"
    sent = " ".join(m["content"] for m in agent_calls[0] if m["role"] == "user")
    assert "explain everything that happened" not in sent and "headache and fever since 3 days" in sent
    assert stored[0]["content"] == long_text.strip()                       # the patient's own message is saved as written


def test_condense_failure_falls_back_to_start_and_end(monkeypatch):
    from app import api

    async def broken(*a, **k):
        raise RuntimeError("down")
    text = "BEGIN " + "words " * 3000 + " FINAL QUESTION"
    out = asyncio.run(api.condense_message(text, broken))
    assert out.startswith("BEGIN") and out.endswith("FINAL QUESTION") and estimate_tokens(out) < estimate_tokens(text) / 2


def test_a_usage_limit_failure_tells_the_patient_to_retry_shortly():
    from app import api
    try:
        try:
            raise llm.TokenLimitReached("tokens per minute")
        except llm.TokenLimitReached as inner:
            raise RuntimeError("GroqCloud failed on every configured model.") from inner
    except RuntimeError as error:
        assert api.busy_or_down(error, "roman") == api.BUSY_MESSAGE["roman"]
    assert api.busy_or_down(RuntimeError("other"), "english") == api.MODEL_DOWN_MESSAGE


def test_a_used_up_daily_quota_is_remembered_and_the_model_is_skipped(monkeypatch):
    monkeypatch.setattr(llm, "_exhausted_until", {})
    monkeypatch.setattr(llm, "_buckets", {})
    monkeypatch.setattr(llm.settings, "GROQ_FALLBACK_MODELS", "model-b")
    tried = []

    async def groq(messages, max_tokens=0, json_mode=False, model=None, timeout=0):
        tried.append(model)
        if model == "model-a":
            error = llm.TokenLimitReached("rate limit reached on tokens per day (tpd): limit 200000, used 199584")
            error.wait = 1403.0
            raise error
        return {"text": "{}", "usage": {}, "provider": "groq", "model": model, "finish_reason": "stop"}
    monkeypatch.setattr(llm, "groq_chat", groq)
    asyncio.run(llm.chat([{"role": "user", "content": "x"}], groq_model="model-a"))
    asyncio.run(llm.chat([{"role": "user", "content": "x"}], groq_model="model-a"))
    assert tried == ["model-a", "model-b", "model-b"]                    # the second turn does not ask the exhausted model again


def test_every_model_out_of_daily_quota_is_a_usage_limit_error(monkeypatch):
    now = llm.time.monotonic()
    monkeypatch.setattr(llm, "_exhausted_until", {"model-a": now + 600, "model-b": now + 600})
    monkeypatch.setattr(llm.settings, "GROQ_FALLBACK_MODELS", "model-b")
    monkeypatch.setattr(llm.settings, "OLLAMA_FALLBACK_ENABLED", False)
    with pytest.raises(Exception) as caught:
        asyncio.run(llm.chat([{"role": "user", "content": "x"}], groq_model="model-a"))
    from app import api
    assert api.busy_or_down(caught.value, "english") == api.BUSY_MESSAGE["english"]


def test_helper_calls_use_the_small_model():
    assert llm.helper_options({"provider": "groq", "groq_model": "openai/gpt-oss-120b"})["groq_model"] == llm.settings.GROQ_SMALL_MODEL
    assert llm.helper_options({"provider": "ollama", "ollama_model": "m"}).get("groq_model") is None


def test_when_every_minute_window_is_full_the_soonest_one_is_waited_for(monkeypatch):
    monkeypatch.setattr(llm, "_exhausted_until", {})
    monkeypatch.setattr(llm, "_buckets", {})
    monkeypatch.setattr(llm.settings, "GROQ_FALLBACK_MODELS", "model-b")
    sleeps, tried = [], []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    async def groq(messages, max_tokens=0, json_mode=False, model=None, timeout=0):
        tried.append(model)
        if len(tried) <= 2:
            error = llm.TokenLimitReached("tokens per minute")
            error.wait = 35.0 if model == "model-a" else 28.0
            raise error
        return {"text": "{}", "usage": {}, "provider": "groq", "model": model, "finish_reason": "stop"}
    monkeypatch.setattr(llm.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(llm, "groq_chat", groq)
    result = asyncio.run(llm.chat([{"role": "user", "content": "x"}], groq_model="model-a", fallback_timeout=60))
    assert result["model"] == "model-b" and sleeps == [28.5] and tried == ["model-a", "model-b", "model-b"]
