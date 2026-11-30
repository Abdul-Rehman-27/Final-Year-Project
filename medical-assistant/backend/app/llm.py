import asyncio
import json
import logging
import re

import httpx
from app.core import settings

logger = logging.getLogger(__name__)
MAX_RATE_WAIT_SECONDS = 20      # a short per-minute rate limit is waited out once; a long one (daily quota) goes straight to the fallback


class TokenLimitReached(Exception):
    pass


class GroqAPIError(Exception):
    pass


class ModelOutputRejected(GroqAPIError):
    """Groq answered 400 because the model's own output was not valid JSON (code json_validate_failed). Nothing is wrong with the request:
    the agent loop treats it like malformed output (one retry), and `chat` still falls back to the local model as for any API error."""


def _error_text(response):
    try:
        return str(response.json().get("error", {}).get("message", response.text)).lower()
    except Exception:
        return response.text.lower()


def _error_code(response):
    """Groq's short error code (for example json_validate_failed). Never the message or the failed generation: they can hold patient text."""
    try:
        error = response.json().get("error", {})
        return str(error.get("code") or error.get("type") or "")[:60]
    except Exception:
        return ""


_TRY_AGAIN = re.compile(r"try again in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:(\d+(?:\.\d+)?)(ms|s))?")


def retry_wait_seconds(response, message: str = "") -> float | None:
    """How long Groq asks us to wait (Retry-After header, else 'try again in 5.2s' in the message). None if unknown."""
    try:
        return float(response.headers.get("retry-after"))
    except (TypeError, ValueError):
        pass
    found = _TRY_AGAIN.search(message or "")
    if not found or not any(found.groups()):
        return None
    hours, minutes, number, unit = found.groups()
    seconds = (int(hours or 0) * 3600) + (int(minutes or 0) * 60)
    if number:
        seconds += float(number) / (1000 if unit == "ms" else 1)
    return seconds


def _token_limit(text):
    return any(term in text for term in ("context_length", "maximum context", "token limit", "tokens per minute", "tokens per day", "too many tokens", "prompt is too long"))


OUTPUT_CAPS = (("qwen/", 800),)      # free-plan output-tokens-per-minute limits: qwen allows 1000 per minute, so one request may not ask for more


def output_cap(model: str, max_tokens: int) -> int:
    for prefix, cap in OUTPUT_CAPS:
        if (model or "").startswith(prefix):
            return min(max_tokens, cap)
    return max_tokens


async def groq_chat(messages, max_tokens=1500, json_mode=False, model=None, timeout=90):
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GroqCloud API key is not configured.")
    async with httpx.AsyncClient(timeout=timeout) as client:
        model = model or settings.GROQ_MODEL
        body = {"model": model, "messages": messages, "max_completion_tokens": output_cap(model, max_tokens), "temperature": 0.1}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if settings.GROQ_REASONING_EFFORT and model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = settings.GROQ_REASONING_EFFORT
        response = await client.post(f"{settings.GROQ_BASE_URL.rstrip('/')}/chat/completions", headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"}, json=body)
    if response.is_error:
        message = _error_text(response)
        wait = retry_wait_seconds(response, message) if response.status_code == 429 else None
        if _token_limit(message):
            error = TokenLimitReached(message)
            error.wait = wait
            raise error
        code = _error_code(response)
        if response.status_code == 400 and code in ("json_validate_failed", "tool_use_failed"):
            error = ModelOutputRejected(f"GroqCloud request failed ({response.status_code}, {code}).")
            try:
                error.failed_generation = str(response.json().get("error", {}).get("failed_generation") or "")
            except Exception:
                error.failed_generation = ""
            raise error
        error = GroqAPIError(f"GroqCloud request failed ({response.status_code}{', ' + code if code else ''}).")
        error.wait = wait
        raise error
    payload = response.json()
    choice = payload["choices"][0]
    return {"text": choice["message"]["content"], "usage": payload.get("usage", {}), "provider": "groq", "model": model, "finish_reason": choice.get("finish_reason")}


async def ollama_chat(messages, max_tokens=700, json_mode=False, selected_model=None, timeout=120):
    async with httpx.AsyncClient(timeout=timeout) as client:
        tags = await client.get(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags")
        tags.raise_for_status()
        available = [model["name"] for model in tags.json().get("models", [])]
        model = selected_model or settings.OLLAMA_MODEL or (available[0] if available else "")
        if not model or model not in available:
            raise RuntimeError("No available Ollama model is configured or installed.")
        request_body = {"model": model, "messages": messages, "stream": False, "options": {"num_predict": max_tokens, "temperature": 0.1}}
        if json_mode:
            request_body["format"] = "json"
        response = await client.post(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/chat", json=request_body)
        response.raise_for_status()
    payload = response.json()
    prompt = payload.get("prompt_eval_count", 0)
    completion = payload.get("eval_count", 0)
    return {"text": payload["message"]["content"], "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}, "provider": "ollama", "model": model, "finish_reason": payload.get("done_reason") or "stop"}


def _json_object_in(text: str) -> str | None:
    """The first complete JSON object inside text (Groq's failed_generation is often valid JSON plus stray text or a code fence), else None."""
    start = (text or "").find("{")
    if start < 0:
        return None
    try:
        value, end = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    return text[start:start + end] if isinstance(value, dict) else None


def _native_tool_call_as_action(text: str) -> str | None:
    """gpt-oss sometimes answers in its own tool-call style, {"name": "tool.find_doctors", "arguments": {...}} (Groq rejects it with tool_use_failed
    and puts it in failed_generation). Translate it to this app's protocol, {"action": "tool", "tool": "find_doctors", "args": {...}}."""
    found = _json_object_in(text)
    if not found:
        return None
    value = json.loads(found)
    if "action" in value:
        return found
    name, arguments = value.get("name") or value.get("tool"), value.get("arguments", value.get("args", {}))
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return None
    name = re.split(r"[./]", name)[-1].strip()
    return json.dumps({"action": "tool", "tool": name, "args": arguments}) if name else None


async def _groq_waiting_once(messages, max_tokens, json_mode, groq_model, timeout):
    """groq_chat, but a short rate limit (Groq says "try again in 5 s") is waited out (up to twice) instead of sending the patient to the slow local model."""
    try:
        return await _groq_rate_limited(messages, max_tokens, json_mode, groq_model, timeout)
    except ModelOutputRejected as rejected:
        # Groq refused the model's JSON. Its failed_generation is often usable (valid object plus stray text): take it, and let the caller's own strict parser decide.
        generation = getattr(rejected, "failed_generation", "")
        if settings.GROQ_DEBUG_LOG:
            logger.warning("groq_debug model=%s failed_generation_len=%d text=%r", groq_model or settings.GROQ_MODEL, len(generation), generation[:400])
        recovered = _native_tool_call_as_action(generation)
        if recovered:
            logger.warning("groq_json_recovered from failed_generation")
            return {"text": recovered, "usage": {}, "provider": "groq", "model": groq_model or settings.GROQ_MODEL, "finish_reason": "stop"}
        logger.warning("groq_json_rejected, retrying once without json mode")
        return await _groq_rate_limited(messages, max_tokens, False, groq_model, timeout)       # the prompt already demands JSON only


async def _groq_rate_limited(messages, max_tokens, json_mode, groq_model, timeout):
    for attempt in range(3):                       # the free tier (8000 tokens per minute) often needs a second wait: the first one frees only part of the window
        try:
            return await groq_chat(messages, max_tokens, json_mode, groq_model, timeout)
        except (TokenLimitReached, GroqAPIError) as error:
            wait = getattr(error, "wait", None)
            if wait is None or wait > MAX_RATE_WAIT_SECONDS or attempt == 2:
                raise
            logger.warning("groq_rate_limited wait=%.1fs (retry %d of 2)", wait, attempt + 1)
            await asyncio.sleep(wait + 0.5)


async def _groq_any_model(messages, max_tokens, json_mode, groq_model, timeout):
    """Try the chosen Groq model, then each GROQ_FALLBACK_MODELS entry; raise the last error only when all failed."""
    models = [groq_model or settings.GROQ_MODEL]
    models += [m.strip() for m in settings.GROQ_FALLBACK_MODELS.split(",") if m.strip() and m.strip() not in models]
    last = None
    for index, model in enumerate(models):
        try:
            result = await _groq_waiting_once(messages, max_tokens, json_mode, model, timeout)
            if index:
                logger.warning("groq_model_switched to=%s", model)
            return result
        except Exception as error:
            last = error
            logger.warning("groq_model_failed model=%s detail=%s", model, str(error)[:120] or type(error).__name__)
    raise last


async def chat(messages, max_tokens=700, json_mode=False, provider="groq", groq_model=None, ollama_model=None, auto_fallback=True, no_timeout=False, fallback_timeout=None):
    # The tiny language / intent checks (a few tokens) should fail fast. The real answer (disease prediction: up to 2000 tokens of structured
    # output from a reasoning model) keeps the original generous waits (Groq 90 s, local model 120 s): cutting them to 25 s made predictions fail.
    small = max_tokens <= 100
    groq_timeout = None if no_timeout else (25 if small else 90)
    ollama_timeout = None if no_timeout else (30 if small and provider != "ollama" else 120)
    if fallback_timeout and ollama_timeout and provider != "ollama":
        ollama_timeout = min(ollama_timeout, fallback_timeout)      # chat turns: a slow local model must not keep the patient waiting for minutes
    if provider == "ollama":
        result = await ollama_chat(messages, max_tokens, json_mode, ollama_model, ollama_timeout)
        result["fallback_used"] = False
        result["fallback_reason"] = None
        return result
    try:
        result = await _groq_any_model(messages, max_tokens, json_mode, groq_model, groq_timeout)
        if result.get("finish_reason") == "length":
            if auto_fallback and settings.OLLAMA_FALLBACK_ENABLED:
                result = await ollama_chat(messages, max_tokens, json_mode, ollama_model, ollama_timeout)
                result["fallback_used"] = True
                result["fallback_reason"] = "token_limit"
            else:
                result["fallback_used"] = False
                result["fallback_reason"] = None
        else:
            result["fallback_used"] = False
            result["fallback_reason"] = None
        return result
    except ModelOutputRejected:
        logger.warning("groq_failed reason=json_rejected")
        if not auto_fallback or fallback_timeout:        # chat turns: the agent has its own single retry, which is faster than the local model
            raise
        fallback_reason = "api_error"
    except TokenLimitReached as error:
        logger.warning("groq_failed reason=token_limit detail=%s", str(error)[:200])      # Groq's own limit text (no patient data)
        if not auto_fallback:
            raise
        fallback_reason = "token_limit"
    except httpx.TimeoutException as error:
        logger.warning("groq_failed reason=timeout detail=%s", type(error).__name__)
        if not auto_fallback:
            raise
        fallback_reason = "timeout"
    except (GroqAPIError, httpx.HTTPError) as error:
        logger.warning("groq_failed reason=api_error detail=%s", str(error)[:120] or type(error).__name__)
        if not auto_fallback:
            raise
        fallback_reason = "api_error"
    except Exception as error:
        logger.warning("groq_failed reason=api_error detail=%s", type(error).__name__)
        if not auto_fallback:
            raise
        fallback_reason = "api_error"

    if not settings.OLLAMA_FALLBACK_ENABLED:
        raise RuntimeError("GroqCloud failed on every configured model.")
    # Any quota, API, timeout or connection problem can use the local model.
    try:
        result = await ollama_chat(messages, max_tokens, json_mode, ollama_model, ollama_timeout)
        result["fallback_used"] = True
        result["fallback_reason"] = fallback_reason
        return result
    except Exception as fallback_error:
        logger.warning("ollama_fallback_failed detail=%s", type(fallback_error).__name__)
        raise RuntimeError("GroqCloud failed and the configured local model is unavailable.") from fallback_error


async def connectivity():
    primary = {"connected": False, "configured": bool(settings.GROQ_API_KEY), "model": settings.GROQ_MODEL, "models": []}
    if settings.GROQ_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.get(f"{settings.GROQ_BASE_URL.rstrip('/')}/models", headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"})
                primary["connected"] = response.is_success
                if response.is_success:
                    primary["models"] = [item.get("id") for item in response.json().get("data", []) if item.get("id")]
        except httpx.HTTPError:
            pass
    fallback = {"connected": False, "models": []}
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags")
            if response.is_success:
                fallback["models"] = [model.get("name") for model in response.json().get("models", [])]
                fallback["connected"] = bool(fallback["models"])
    except httpx.HTTPError:
        pass
    if settings.GROQ_MODEL not in primary["models"]:
        primary["models"].append(settings.GROQ_MODEL)
    return {"primary": primary, "fallback": fallback, "active": "groq" if primary["connected"] else ("ollama" if fallback["connected"] else "none")}
