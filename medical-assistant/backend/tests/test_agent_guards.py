"""Phase 2: send_message with AGENT_ENABLED=true, driven by a scripted model."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest
from fastapi.testclient import TestClient

from app import api
from app.core import settings
from app.hospital_connector import HospitalConnector
from app.main import app
from test_hospital_connector import NOW, make_portal

TRIAGE = {"type": "medical", "symptoms": ["chest pain"], "condition": "Chest discomfort", "possible_causes": [{"name": "Strain", "percent": 50}], "quick_tips": ["rest"],
          "emergency": {"level": "see_doctor_soon", "reason": "see a doctor"}, "follow_up_question": ""}
EMERGENCY = {**TRIAGE, "emergency": {"level": "emergency", "reason": "call for help"}}


def tool(name, **args):
    return json.dumps({"action": "tool", "tool": name, "args": args})


def final(reply):
    return json.dumps({"action": "final", "reply": reply})


class Script:
    def __init__(self, *outputs):
        self.outputs, self.seen = list(outputs), []

    async def __call__(self, messages, **kwargs):
        self.seen.append(messages)
        return {"text": self.outputs.pop(0), "usage": {"total_tokens": 1}, "provider": "fake", "model": "fake"}


@pytest.fixture()
def chat_env(monkeypatch, tmp_path):
    url, _ = make_portal(tmp_path)
    monkeypatch.setattr(api, "connector", HospitalConnector(url, now=lambda: NOW))
    monkeypatch.setattr(settings, "AGENT_ENABLED", True)

    clients = []

    def start(*outputs, portal_bridge=True):
        script = Script(*outputs)
        monkeypatch.setattr(api, "chat", script)
        client = TestClient(app)
        client.__enter__()            # runs the app start-up that creates the chat tables
        clients.append(client)

        def send(text):
            conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "99"}).json()["id"]
            r = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "99", "message": text, "portal_bridge": portal_bridge})
            assert r.status_code == 200
            return r.json()
        return script, send
    yield start
    for client in clients:
        client.__exit__(None, None, None)


def test_symptoms_give_triage_plus_doctor_cards(chat_env):
    # The assessment is ONE model call with no tools (token budget): the model names the department, the server finds that department's doctors.
    script, send = chat_env(final({**TRIAGE, "recommended_specialty": "Cardiology"}))
    reply = send("I have had a sore throat for two days")      # plan phase 2: chest pain is an emergency sign now (own test below)
    s = reply["structured"]
    assert s["type"] == "medical" and s["booking_enabled"] is True and s["recommended_specialty"] == "Cardiology"
    assert s["doctors"][0]["name"] == "Dr. Sana Malik" and s["doctors"][0]["slots"] == ["10:00", "10:30", "11:30"]
    assert len(script.seen) == 1
    assert "(none: always answer with a final action)" in script.seen[0][0]["content"]       # no tool list in the assessment prompt


def test_emergency_shows_no_doctor_cards(chat_env):
    _, send = chat_env(tool("find_doctors", specialty="cardiology"), final(EMERGENCY))
    reply = send("crushing chest pain")
    assert reply["structured"]["emergency"]["level"] == "emergency" and "doctors" not in reply["structured"]


def test_emergency_first_answer_runs_no_tool(chat_env):
    """Plan phase 2: an emergency sign is answered by the server at once - no clarification, no model call, no tool."""
    script, send = chat_env(final(EMERGENCY))
    reply = send("crushing chest pain")
    assert len(script.seen) == 0
    assert reply["structured"]["type"] == "emergency" and reply["structured"]["emergency"]["level"] == "emergency"


def test_doctor_question_uses_message_reply_and_cards(chat_env):
    _, send = chat_env(tool("next_slots", doctor_id=10), final({"type": "message", "message": "Dr. Sana is free on Monday."}))
    reply = send("when is the cardiologist free?")
    assert reply["structured"]["type"] == "doctors" and reply["structured"]["doctors"][0]["date"] == "2026-11-30"
    assert reply["answer"] == "Dr. Sana is free on Monday."


def test_hospital_question_builds_the_card_from_the_tool(chat_env):
    _, send = chat_env(tool("get_hospital_info"), final({"type": "message", "message": "Here is the hospital info."}))
    reply = send("what is your address?")
    assert reply["structured"]["type"] == "hospital" and reply["structured"]["hospital"]["address"] == "Main Road"


def test_patient_id_from_the_model_is_ignored(chat_env):
    script, send = chat_env(tool("my_appointments", patient_id="1234"), final({"type": "message", "message": "You have none."}))
    send("do I have appointments?")
    result_message = next(m for m in script.seen[1] if m["content"].startswith("TOOL RESULT"))
    assert "1234" not in result_message["content"]


def test_standalone_mode_does_not_offer_patient_tools(chat_env):
    script, send = chat_env(final({"type": "message", "message": "hello"}), portal_bridge=False)
    send("hi")
    system = script.seen[0][0]["content"]
    assert "my_appointments" not in system and "find_doctors" in system


def test_step_cap_and_malformed_output_give_the_safe_message(chat_env):
    _, send = chat_env("not json", "still not json")
    reply = send("hello there")
    assert reply["answer"] == api.NO_REPLY_MESSAGE and reply["structured"] is None


def test_provider_down_gives_the_model_down_message(chat_env, monkeypatch):
    _, send = chat_env("x")

    async def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(api, "chat", boom)
    assert send("hello")["answer"] == api.MODEL_DOWN_MESSAGE


def test_flag_off_is_triage_only(monkeypatch, tmp_path):
    """Phase 6b: with AGENT_ENABLED=false the chat makes one triage call with no tools. Doctor, hospital and booking questions are NOT answered from data."""
    url, _ = make_portal(tmp_path)
    monkeypatch.setattr(api, "connector", HospitalConnector(url, now=lambda: NOW))
    monkeypatch.setattr(settings, "AGENT_ENABLED", False)
    calls = []

    async def fake_chat(messages, **kw):
        calls.append(messages)
        return {"text": '{"type": "message", "message": "TRIAGE ONLY"}', "usage": {}, "provider": "fake", "model": "fake"}
    monkeypatch.setattr(api, "chat", fake_chat)
    monkeypatch.setattr(api, "language_is_unclear", lambda text: False)
    with TestClient(app) as client:
        conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "99"}).json()["id"]
        r = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "99", "message": "Which cardiologist is available on Monday?", "portal_bridge": True}).json()
    assert r["answer"] == "TRIAGE ONLY" and r["structured"]["type"] == "message"
    assert len(calls) == 1 and calls[0][0]["content"] == api.REPLY_SYSTEM_PROMPT       # one call, the triage prompt, no agent protocol


def test_flag_off_never_shows_raw_json(monkeypatch):
    monkeypatch.setattr(settings, "AGENT_ENABLED", False)

    async def fake_chat(messages, **kw):
        return {"text": '{"broken json', "usage": {}, "provider": "fake", "model": "fake"}
    monkeypatch.setattr(api, "chat", fake_chat)
    monkeypatch.setattr(api, "language_is_unclear", lambda text: False)
    with TestClient(app) as client:
        conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "p-off"}).json()["id"]
        r = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "p-off", "message": "I have a mild headache since yesterday"}).json()
    assert r["answer"] == api.NO_REPLY_MESSAGE and r["structured"] is None


def test_doctors_on_date_counts_as_a_data_tool_and_an_iso_date_is_not_a_phone_number():
    from app import tools as t
    from app.agent import ToolCall
    reply = {"type": "message", "message": "On 2026-12-05 these doctors are free at 10:00 AM."}
    assert t.ungrounded_facts(reply, [ToolCall("doctors_on_date", True, {"doctors": []})]) is False
    assert t.ungrounded_facts({"type": "message", "message": "On 2026-12-05 call 0300-1234567."}, []) is True


def test_booking_request_detection():
    from app import tools as t
    assert t.is_booking_request("I want to book an appointment") and t.is_booking_request("mujhe appointment chahiye")
    assert not t.is_booking_request("what are the visiting hours")


def test_a_records_question_answered_without_a_record_tool_gets_a_note():
    from app import tools as t
    from app.agent import ToolCall
    names = {"list_my_lab_bookings", "list_my_lab_reports", "find_doctors"}
    reply = {"type": "message", "message": "Here is what I found."}
    for text in ("list all my lab bookings", "is there any booked lab test", "list down my lab reports", "meri reports dikhao", "میری لیب رپورٹ دکھائیں"):
        assert t.tool_review_note(text, reply, [], names) == t.RECORD_NOTE, text
    assert t.tool_review_note("list all my lab bookings", reply, [ToolCall("list_my_lab_bookings", True, {"shown_to_patient": "x"})], names) is None
    assert t.tool_review_note("what does a blood test measure", reply, [], names) is None
    assert t.tool_review_note("list all my lab bookings", reply, [], {"find_doctors"}) is None      # records not offered (portal off)
