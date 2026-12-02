"""Token budgeting for Groq's free tier (every model: 8000 tokens per minute, and ONE request may not ask for more than that,
counting the prompt AND max_completion_tokens; a bigger request gets 413 "Request too large", which no waiting can fix).

This module never calls a model. It only estimates sizes and shrinks a message list so it fits a budget, in this order (the
least useful text goes first, the patient's own question last):
  1. older chat messages are cut to HISTORY_MESSAGE_CHARS each;
  2. the oldest chat messages are dropped (the cut never starts on an assistant reply);
  3. tool results of the current turn are cut shorter and shorter;
  4. extra system notes (records, evidence) are cut;
  5. the patient's newest message is shortened, keeping its start and its end.
The first message (the system prompt) is never changed.

Estimates are deliberately pessimistic (Urdu script costs about one token per 1.5 characters, English about one per 4) so the
real count Groq makes is lower than ours; `llm.py` still learns from a 413 and shrinks again if an estimate was too low.
"""
from __future__ import annotations

import json
import math

HISTORY_MESSAGE_CHARS = 700          # an older chat message the model sees is cut to this
PER_MESSAGE_OVERHEAD = 6             # role markers and separators Groq adds per message
TOOL_RESULT_STEPS = (3000, 1500, 700, 300)
NOTE_STEPS = (1500, 600, 200)
CUT_MARK = " …[shortened]… "
TOOL_PREFIX = "TOOL RESULT"


def estimate_tokens(text) -> int:
    if not text:
        return 0
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False, default=str)
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    other = len(text) - ascii_chars
    return math.ceil(ascii_chars / 3.6 + other / 1.4)


def message_tokens(messages: list[dict]) -> int:
    return sum(estimate_tokens(m.get("content")) + PER_MESSAGE_OVERHEAD for m in messages) + 3


def shorten(text: str, limit: int) -> str:
    """At most `limit` characters, keeping the start (60 %) and the end (40 %): symptoms and the actual question are often at the end."""
    if not isinstance(text, str) or len(text) <= limit:
        return text
    if limit <= len(CUT_MARK) + 20:
        return text[:limit]
    room = limit - len(CUT_MARK)
    head = int(room * 0.6)
    return text[:head].rstrip() + CUT_MARK + text[len(text) - (room - head):].lstrip()


def _is_tool_result(message: dict) -> bool:
    return message.get("role") == "user" and str(message.get("content") or "").startswith(TOOL_PREFIX)


def _latest_patient_index(messages: list[dict]) -> int | None:
    for index in range(len(messages) - 1, 0, -1):
        if messages[index].get("role") == "user" and not _is_tool_result(messages[index]):
            return index
    return None


def fit_messages(messages: list[dict], budget: int) -> list[dict]:
    """A new list that fits `budget` estimated prompt tokens (or is as small as these rules can make it). The input is never changed."""
    out = [dict(m) for m in messages]
    if message_tokens(out) <= budget or len(out) < 2:
        return out
    latest = _latest_patient_index(out)

    # 1. older chat messages: cut each one
    for index in range(1, latest if latest is not None else len(out)):
        if out[index].get("role") in ("user", "assistant") and not _is_tool_result(out[index]):
            out[index]["content"] = shorten(out[index].get("content") or "", HISTORY_MESSAGE_CHARS)
    if message_tokens(out) <= budget:
        return out

    # 2. drop the oldest chat messages (system notes stay), never the newest patient message
    while message_tokens(out) > budget:
        latest = _latest_patient_index(out)
        victims = [i for i in range(1, latest if latest is not None else 0) if out[i].get("role") in ("user", "assistant")]
        if not victims:
            break
        out.pop(victims[0])
        latest = _latest_patient_index(out)        # an assistant reply must not open the history
        while latest is not None:
            first_chat = next((i for i in range(1, latest) if out[i].get("role") in ("user", "assistant")), None)
            if first_chat is None or out[first_chat].get("role") == "user":
                break
            out.pop(first_chat)
            latest = _latest_patient_index(out)
    if message_tokens(out) <= budget:
        return out

    # 3. tool results (cards are built from the full result on the server; the model only needs the gist)
    for limit in TOOL_RESULT_STEPS:
        for message in out:
            if _is_tool_result(message):
                message["content"] = shorten(message["content"], limit)
        if message_tokens(out) <= budget:
            return out

    # 4. extra system notes (patient records, evidence, language note...), longest first
    for limit in NOTE_STEPS:
        for message in out[1:]:
            if message.get("role") == "system":
                message["content"] = shorten(message.get("content") or "", limit)
        if message_tokens(out) <= budget:
            return out

    # 5. the patient's own newest message: keep its start and end
    latest = _latest_patient_index(out)
    if latest is not None:
        others = message_tokens(out) - estimate_tokens(out[latest]["content"])
        room_tokens = max(budget - others - 4, 60)          # a few tokens of slack: the estimate rounds up per message
        text = out[latest]["content"]
        ratio = max(estimate_tokens(text), 1) / max(len(text), 1)     # tokens per character for THIS text
        out[latest]["content"] = shorten(text, max(int(room_tokens / ratio), 200))
    return out
