"""Second emergency layer (one short model call) and the self-harm response, through the real API."""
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
from app.query_understanding import understand

CARD = {"type": "medical", "symptoms": ["x"], "condition": "A short description", "possible_causes": ["A mild cause"], "quick_tips": ["Rest"], "emergency": {"level": "not_emergency", "reason": ""}}


class Model:
    def __init__(self, check_answer="none", check_raises=False):
        self.check_answer, self.check_raises, self.check_messages, self.answer_calls = check_answer, check_raises, [], 0

    async def __call__(self, messages, **kwargs):
        if str(messages[0]["content"]).startswith("Emergency check"):
            self.check_messages.append(messages)
            if self.check_raises:
                raise RuntimeError("provider down")
            return {"text": json.dumps({"emergency": self.check_answer}), "usage": {}, "provider": "fake", "model": "fake"}
        if str(messages[0]["content"]).startswith("Decide which writing style"):
            return {"text": "{}", "usage": {}, "provider": "fake", "model": "fake"}
        self.answer_calls += 1
        return {"text": json.dumps({"action": "final", "reply": CARD}), "usage": {}, "provider": "fake", "model": "fake"}


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setattr(settings, "AGENT_ENABLED", True)
    monkeypatch.setattr(settings, "MEDICAL_EMERGENCY_MODEL_CHECK", True)

    def make(**kwargs):
        model = Model(**kwargs)
        monkeypatch.setattr(api, "chat", model)
        client = TestClient(app)
        client.__enter__()
        conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "p1"}).json()["id"]

        def send(text):
            r = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "p1", "message": text})
            assert r.status_code == 200
            return r.json()
        return model, send, client
    return make


@pytest.mark.parametrize("text,lang", [("I want to end my life", "english"), ("i want to kill myself", "english"), ("mujhe khudkushi ka khayal aa raha hai", "roman"),
                                       ("main marna chahta hoon", "roman"), ("میں خودکشی کرنا چاہتا ہوں", "urdu")])
def test_self_harm_gets_the_supportive_emergency_response_with_no_model_call(env, text, lang):
    model, send, _ = env()
    body = send(text)
    s = body["structured"]
    assert s["type"] == "emergency" and s["message"] == medical_safety.EMERGENCY_TEXT["self_harm"][lang]["message"]
    assert not any(k in s for k in ("doctors", "possible_causes", "quick_tips", "follow_up_question")) and "?" not in s["message"] and "؟" not in s["message"]
    assert model.check_messages == [] and model.answer_calls == 0


def test_self_harm_text_is_not_the_generic_one_and_all_languages_exist():
    for lang in ("english", "urdu", "roman"):
        assert medical_safety.EMERGENCY_TEXT["self_harm"][lang]["message"] != medical_safety.EMERGENCY_TEXT[lang]["message"]


def test_about_to_die_uses_the_general_emergency_text():
    assert "dying" in understand("I feel like I am dying", "english").emergency_signals
    assert medical_safety.assess_turn("mujhe lagta hai main marne wala hoon", "roman", {}).reply["message"] == medical_safety.EMERGENCY_TEXT["roman"]["message"]


def test_model_flag_turns_an_unrecognised_message_into_the_emergency_response(env):
    model, send, client = env(check_answer="medical")
    body = send("his lips are blue and he is cold and clammy")      # not in the word list
    assert body["structured"]["type"] == "emergency" and model.answer_calls == 0 and len(model.check_messages) == 1


def test_model_self_harm_flag_gets_the_self_harm_text(env):
    model, send, _ = env(check_answer="self_harm")
    assert send("nothing matters to me anymore and I am done")["structured"]["message"] == medical_safety.EMERGENCY_TEXT["self_harm"]["english"]["message"]


def test_model_says_none_the_normal_flow_goes_on(env):
    model, send, _ = env(check_answer="none")
    body = send("I have a sore throat for two days")
    assert body["structured"]["type"] == "medical" and model.answer_calls == 1


def test_a_failing_check_never_blocks_or_changes_the_answer(env):
    model, send, _ = env(check_raises=True)
    assert send("I have a sore throat for two days")["structured"]["type"] == "medical"
    assert send("hello there my friend")["structured"]["type"] in ("message", "medical")


def test_the_check_sees_only_this_message(env):
    model, send, _ = env()
    send("I have a headache")
    send("for 2 days")
    assert all(len(m) == 2 and m[1]["role"] == "user" for m in model.check_messages)
    assert model.check_messages[-1][1]["content"] == "for 2 days"


@pytest.mark.parametrize("text", ["hello", "thanks", "I need a cardiologist", "what does my lab report mean", "what is diabetes"])
def test_no_check_for_greetings_doctor_record_and_general_questions(env, text):
    model, send, _ = env()
    send(text)
    assert model.check_messages == []


def test_flag_off_means_no_check(env, monkeypatch):
    model, send, _ = env(check_answer="medical")
    monkeypatch.setattr(settings, "MEDICAL_EMERGENCY_MODEL_CHECK", False)
    assert send("his lips are blue and he is cold and clammy")["structured"]["type"] != "emergency" and model.check_messages == []


def test_a_model_flag_clears_the_clarification_episode(env):
    model, send, client = env()
    send("I have a headache")                                      # asks the duration, episode open
    model.check_answer = "medical"
    assert send("my vision just went dark and I cannot move my arm")["structured"]["type"] == "emergency"
    model.check_answer = "none"
    assert send("I have a cough")["structured"]["message"] == medical_safety.QUESTIONS["duration"]["english"]
