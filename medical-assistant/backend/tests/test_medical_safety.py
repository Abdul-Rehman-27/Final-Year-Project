"""Phase 2: emergency check, conversational clarification, state across turns, response-mode gate, through the real API."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app import api, medical_safety
from app.core import settings
from app.main import app

CARD = {"type": "medical", "symptoms": ["headache"], "condition": "A headache for two days", "possible_causes": ["Tension"], "quick_tips": ["**Rest**"],
        "emergency": {"level": "not_emergency", "reason": ""}}
BANNED = ("possible_causes", "follow_up_question", "quick_tips", "doctors", "symptoms", "condition")


class Model:
    def __init__(self, reply=CARD):
        self.calls, self.reply = [], reply

    async def __call__(self, messages, **kwargs):
        self.calls.append(messages)
        return {"text": json.dumps({"action": "final", "reply": self.reply}), "usage": {}, "provider": "fake", "model": "fake"}


@pytest.fixture()
def env(monkeypatch):
    model = Model()
    monkeypatch.setattr(api, "chat", model)
    monkeypatch.setattr(settings, "AGENT_ENABLED", True)
    with TestClient(app) as client:
        conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "p1"}).json()["id"]

        def send(text, conv=None):
            r = client.post(f"/api/v1/chat/sessions/{conv or conversation}/messages", json={"patient_id": "p1", "message": text})
            assert r.status_code == 200
            return r.json()
        yield model, send, client, conversation


def assert_plain_message(body, expect=None):
    s = body["structured"]
    assert s["type"] == "message" and s["message"].strip()
    assert not any(key in s for key in BANNED) and "%" not in body["answer"]
    if expect:
        assert expect in s["message"]


def test_headache_gets_the_duration_question_as_a_plain_message(env):
    model, send, *_ = env
    body = send("I have a headache")
    assert_plain_message(body, "How long have you been experiencing these symptoms?")
    assert model.calls == []                     # clarification costs no model call


def test_supervisor_example_gets_a_plain_roman_urdu_message(env):
    model, send, *_ = env
    body = send("mujhy bemari k baray ma batain")
    assert_plain_message(body)
    assert body["language"] == "roman" and body["answer"] == medical_safety.QUESTIONS["symptoms"]["roman"] and model.calls == []


def test_clarification_is_in_the_patients_language(env):
    _, send, *_ = env
    assert send("مجھے بخار ہے")["answer"] == medical_safety.QUESTIONS["duration"]["urdu"]
    assert send("mujhe sar mein dard hai")["answer"] == medical_safety.QUESTIONS["duration"]["roman"]


def test_answer_keeps_the_earlier_context_and_then_the_model_is_called_once(env):
    model, send, client, conversation = env
    send("I have a headache")
    body = send("for 2 days")
    assert body["structured"]["type"] == "medical" and len(model.calls) == 1
    note = " ".join(m["content"] for m in model.calls[0] if m["role"] == "system")
    assert "symptoms: headache" in note and "duration: for 2 days" in note and "severity: not stated" in note
    assert "follow_up_question" not in body["structured"]
    state = client.get(f"/api/v1/chat/sessions/{conversation}", params={"patient_id": "p1"}).json()["state"]
    assert medical_safety.CONTEXT_KEY not in state          # the finished episode is cleared


def test_a_question_is_never_asked_twice_and_i_dont_know_is_an_answer(env):
    model, send, *_ = env
    send("I have a headache")
    body = send("I don't know")
    assert body["structured"]["type"] == "medical" and len(model.calls) == 1
    assert "duration: unknown" in " ".join(m["content"] for m in model.calls[0] if m["role"] == "system")


def test_a_free_text_answer_is_kept_in_the_patients_own_words(env):
    model, send, *_ = env
    send("mujhe bukhar hai")
    send("jab se baarish mein bheega")
    note = " ".join(m["content"] for m in model.calls[0] if m["role"] == "system")
    assert "duration: jab se baarish mein bheega" in note


def test_full_details_in_one_message_skip_the_clarification(env):
    model, send, *_ = env
    body = send("I have had a headache for 2 days")
    assert body["structured"]["type"] == "medical" and len(model.calls) == 1


@pytest.mark.parametrize("text", ["crushing chest pain", "mere seene mein dard hai", "مجھے سانس لینے میں تکلیف ہے", "my 3 month old baby has fever"])
def test_emergency_is_answered_at_once_without_a_question_or_model(env, text):
    model, send, *_ = env
    body = send(text)
    s = body["structured"]
    assert s["type"] == "emergency" and s["emergency"]["level"] == "emergency" and "?" not in s["message"] and "؟" not in s["message"]
    assert not any(key in s for key in ("doctors", "possible_causes", "follow_up_question")) and model.calls == []


def test_emergency_in_a_reply_to_a_clarification_question_takes_priority(env):
    model, send, *_ = env
    send("I have a headache")
    body = send("now I also have chest pain")
    assert body["structured"]["type"] == "emergency" and model.calls == []


def test_a_model_that_says_emergency_becomes_the_emergency_response(env):
    model, send, *_ = env
    model.reply = {**CARD, "emergency": {"level": "emergency", "reason": "x"}, "doctors": []}
    body = send("I have had a headache for 2 days")
    assert body["structured"]["type"] == "emergency" and "doctors" not in body["structured"]


def test_unrecognised_complaint_cannot_get_an_eager_card(env):
    """A complaint outside the word list reaches the model, which jumps to a card: the gate replaces it with a question."""
    model, send, *_ = env
    body = send("mera dil ghabra raha hai")           # not in the symptom list
    assert_plain_message(body)
    assert len(model.calls) <= 1


def test_general_question_and_doctor_search_are_not_blocked(env):
    model, send, *_ = env
    assert send("what is diabetes?")["structured"]["type"] == "medical"
    model.reply = {"type": "message", "message": "Here are the doctors."}
    assert send("I need a cardiologist")["structured"]["type"] in ("message", "doctors")


def test_greeting_does_not_consume_the_pending_question(env):
    model, send, client, conversation = env
    send("I have a headache")
    model.reply = {"type": "message", "message": "Hello! How can I help?"}
    send("hello")
    body = send("3 days")
    assert body["structured"]["type"] in ("medical", "message") and model.calls


def test_history_with_the_old_follow_up_field_still_loads(env):
    _, send, client, conversation = env
    with api.db.connect() as conn:
        conn.execute("INSERT INTO messages(conversation_id, role, content, structured) VALUES (?, 'assistant', 'old', ?)",
                     (conversation, json.dumps({"type": "medical", "symptoms": ["x"], "follow_up_question": "old question?", "possible_causes": [{"name": "A", "percent": 50}]})))
    messages = client.get(f"/api/v1/chat/sessions/{conversation}", params={"patient_id": "p1"}).json()["messages"]
    assert messages[-1]["structured"]["follow_up_question"] == "old question?"      # stored as is; the frontend ignores it (phase 8)


def test_triage_only_mode_uses_the_same_gate(monkeypatch):
    model = Model()
    monkeypatch.setattr(api, "chat", model)
    monkeypatch.setattr(settings, "AGENT_ENABLED", False)
    with TestClient(app) as client:
        conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "p9"}).json()["id"]
        r = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "p9", "message": "I have a headache"}).json()
    assert_plain_message(r, "How long")
    assert model.calls == []


def test_a_reply_that_adds_a_symptom_is_not_taken_as_the_duration(env):
    model, send, client, conversation = env
    send("I have a headache")
    body = send("I also have a fever")
    assert_plain_message(body, "How long")                       # the duration is still missing
    body = send("both for 3 days")
    assert body["structured"]["type"] == "medical"
    note = " ".join(m["content"] for m in model.calls[0] if m["role"] == "system")
    assert "headache" in note and "fever" in note and "duration: for 3 days" in note
