"""Calls Groq directly with the assistant's real prompt, once per model, and prints what comes back.
Run inside the api container:   sudo docker compose exec api python scripts/groq_probe.py "Book me with Dr. Haroon tomorrow"
Shows, per model: HTTP status, Groq error code, the model's own output (also when Groq rejected it) and the token usage."""
import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import agent, tools                                   # noqa: E402
from app.api import REPLY_SYSTEM_PROMPT, doctor_matches        # noqa: E402
from app.core import settings                                  # noqa: E402

message = sys.argv[1] if len(sys.argv) > 1 else "Book me with Dr. Haroon tomorrow"
if not settings.GROQ_API_KEY:
    sys.exit("GROQ_API_KEY is empty (set it in backend/.env)")
tool_list = tools.build_tools(connector=None, portal_on=True, local_doctors=doctor_matches, search=None)
system = agent.build_system_prompt(tool_list, REPLY_SYSTEM_PROMPT + tools.AGENT_RULES)
models = [settings.GROQ_MODEL] + [m.strip() for m in settings.GROQ_FALLBACK_MODELS.split(",") if m.strip()]
for model in models:
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": message}],
            "max_completion_tokens": 800 if model.startswith("qwen/") else 2000, "temperature": 0, "response_format": {"type": "json_object"}}
    if model.startswith("openai/gpt-oss") and settings.GROQ_REASONING_EFFORT:
        body["reasoning_effort"] = settings.GROQ_REASONING_EFFORT
    r = httpx.post(f"{settings.GROQ_BASE_URL.rstrip('/')}/chat/completions", json=body, timeout=90, headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"})
    print(f"\n=== {model}: HTTP {r.status_code}, prompt about {len(system) // 4} tokens")
    data = r.json()
    if r.is_success:
        choice = data["choices"][0]
        print("finish_reason:", choice.get("finish_reason"), "| usage:", data.get("usage"))
        print("output:", choice["message"].get("content"))
    else:
        error = data.get("error", {})
        print("code:", error.get("code"), "| message:", str(error.get("message"))[:300])
        print("model's rejected output:", repr(error.get("failed_generation"))[:800])
