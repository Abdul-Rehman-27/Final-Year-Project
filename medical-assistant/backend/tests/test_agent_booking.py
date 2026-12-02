"""Phase 3: propose / confirm rules, with a real (SQLite) portal database and a fixed, movable server clock."""
import asyncio
import json
import os
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import agent, api, proposals, tools
from app.core import settings
from app.hospital_connector import HospitalConnector
from app.main import app
from test_hospital_connector import NOW, make_portal

PATIENT, CONVERSATION = "99", "conv-1"
MONDAY = "2026-11-30"


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now

    def after(self, seconds):
        self.now = self.now + timedelta(seconds=seconds)


@pytest.fixture()
def world(tmp_path):
    url, engine = make_portal(tmp_path)
    clock = Clock()
    connector = HospitalConnector(url, now=clock)
    with engine.begin() as c:   # the patient already has one appointment: Dr. Sana, Monday 10:00 Karachi (05:00 UTC)
        c.execute(text("INSERT INTO portal_appointments (id, patient_id, doctor_id, starts_at, status, duration_minutes, token_no, booking_no, room_label, visit_status) "
                       "VALUES (5, 99, 10, '2026-11-30 05:00:00.000000', 'confirmed', 30, 'C-01', 'APT-0005', 'Room 4', 'scheduled')"))
    return type("World", (), {"connector": connector, "engine": engine, "clock": clock, "state": {}})


def tool_map(world, portal_on=True, state=None):
    return {t.name: t for t in tools.build_tools(connector=world.connector, portal_on=portal_on)}


def context(world, patient=PATIENT, conversation=CONVERSATION, language="english"):
    return agent.AgentContext(patient_id=patient, conversation_id=conversation, language=language, state=world.state)


def run(coro):
    return asyncio.run(coro)


def propose(world, time="10:30", **kwargs):
    return run(tool_map(world)["propose_book"].run(context(world, **kwargs), doctor_id=10, date_text=MONDAY, time_text=time))


def confirm(world, proposal_id, patient=PATIENT, conversation=CONVERSATION):
    return run(proposals.confirm_proposal(world.state, proposal_id, patient_id=patient, conversation_id=conversation, connector=world.connector))


def issued(world):
    return world.state.get("actions", {})


# ---------------------------------------------------------------- propose then confirm
def test_propose_book_stores_a_proposal_and_does_not_issue_anything(world):
    result = propose(world)
    assert result["action"] == "book" and result["expires_in_seconds"] == 600
    stored = world.state["proposals"][result["proposal_id"]]
    assert stored["patient_id"] == PATIENT and stored["conversation_id"] == CONVERSATION and stored["used"] is False
    assert not issued(world)


def test_confirm_issues_one_portal_action_and_marks_it_used(world):
    pid = propose(world)["proposal_id"]
    result = confirm(world, pid)
    assert result["status"] == "issued"
    assert result["structured"]["type"] == "portal_action" and result["structured"]["action"] == "book"
    assert result["structured"]["params"] == {"doctor_id": 10, "date": MONDAY, "time": "10:30"}
    assert world.state["proposals"][pid]["used"] is True
    assert len(issued(world)) == 1


def test_repeated_confirm_is_refused_and_issues_nothing_more(world):
    pid = propose(world)["proposal_id"]
    confirm(world, pid)
    again = confirm(world, pid)
    assert again["status"] == "already_used" and again["structured"] is None
    assert len(issued(world)) == 1


def test_confirm_for_another_patient_or_conversation_is_refused(world):
    pid = propose(world)["proposal_id"]
    assert confirm(world, pid, patient="98")["status"] == "not_found"
    assert confirm(world, pid, conversation="conv-2")["status"] == "not_found"
    assert confirm(world, "0" * 32)["status"] == "not_found"
    assert not issued(world) and world.state["proposals"][pid]["used"] is False


def test_the_model_cannot_choose_the_patient(world):
    """A patient id written by the model is dropped by the agent loop; the proposal belongs to the verified patient."""
    spec = tool_map(world)["propose_book"]
    args, dropped = agent.clean_args(spec, {"doctor_id": 10, "date_text": MONDAY, "time_text": "10:30", "patient_id": 5})
    assert dropped == 1 and "patient_id" not in args
    result = run(spec.run(context(world), **args))
    assert world.state["proposals"][result["proposal_id"]]["patient_id"] == PATIENT


# ---------------------------------------------------------------- expiry (fixed clock)
def test_accepted_at_599_seconds_refused_at_601(world):
    fresh = propose(world)["proposal_id"]
    world.clock.after(599)
    assert confirm(world, fresh)["status"] == "issued"
    stale = propose(world, time="11:30")["proposal_id"]
    world.clock.after(601)
    result = confirm(world, stale)
    assert result["status"] == "expired" and result["structured"] is None
    assert world.state["proposals"][stale]["closed"] == "expired" and world.state["proposals"][stale]["used"] is False
    assert len(issued(world)) == 1                       # only the first one was ever issued


def test_expired_then_yes_never_books(world):
    propose(world)
    world.clock.after(601)
    first = run(proposals.direct_reply(world.state, "yes", patient_id=PATIENT, conversation_id=CONVERSATION, connector=world.connector))
    assert "expired" in first[0].lower() and first[1] is None
    again = run(proposals.direct_reply(world.state, "yes", patient_id=PATIENT, conversation_id=CONVERSATION, connector=world.connector))
    assert again is None                                  # nothing is open any more: the message goes to the model, which has no confirm tool
    assert not issued(world)


def test_ttl_can_be_shortened_but_never_lengthened():
    assert proposals.ttl_seconds(1000) == 600 and proposals.ttl_seconds(5) == 30 and proposals.ttl_seconds(120) == 120


def test_new_proposal_after_expiry_runs_a_fresh_availability_check(world):
    old = propose(world)["proposal_id"]
    world.clock.after(601)
    with world.engine.begin() as c:                        # somebody else takes 10:30 meanwhile
        c.execute(text("INSERT INTO portal_appointments (id, patient_id, doctor_id, starts_at, status, duration_minutes, visit_status) VALUES (6, 50, 10, '2026-11-30 05:30:00.000000', 'pending', 30, 'scheduled')"))
    again = propose(world)
    assert again["error"] == "slot_not_free"              # the same request is checked again, not revived
    assert "10:30" not in again["doctor"]["slots"]
    assert confirm(world, old)["status"] == "expired"
    other = propose(world, time="11:30")
    assert other["proposal_id"] != old


# ---------------------------------------------------------------- the world changes between propose and confirm
def test_slot_taken_between_propose_and_confirm_is_refused_with_current_options(world):
    pid = propose(world)["proposal_id"]
    with world.engine.begin() as c:
        c.execute(text("INSERT INTO portal_appointments (id, patient_id, doctor_id, starts_at, status, duration_minutes, visit_status) VALUES (6, 50, 10, '2026-11-30 05:30:00.000000', 'confirmed', 30, 'scheduled')"))
    result = confirm(world, pid)
    assert result["status"] == "changed"
    assert result["structured"]["type"] == "doctors" and "10:30" not in result["structured"]["doctors"][0]["slots"]
    assert world.state["proposals"][pid]["used"] is False and world.state["proposals"][pid]["closed"] == "changed"
    assert not issued(world)


def test_propose_book_for_a_slot_that_is_not_free_stores_nothing(world):
    result = propose(world, time="10:00")                 # the patient's own appointment is at 10:00
    assert result["error"] == "slot_not_free"
    assert "proposals" not in world.state or not world.state["proposals"]
    assert propose(world, time="25:00")["error"] == "invalid_time"
    assert run(tool_map(world)["propose_book"].run(context(world), doctor_id=10, date_text="tomorrow", time_text="10:30"))["error"] == "invalid_date"
    assert run(tool_map(world)["propose_book"].run(context(world), doctor_id=999, date_text=MONDAY, time_text="10:30"))["error"] == "unknown_doctor"


def test_a_new_proposal_closes_the_older_open_one(world):
    first = propose(world)["proposal_id"]
    second = propose(world, time="11:30")["proposal_id"]
    assert world.state["proposals"][first]["closed"] == "superseded"
    assert confirm(world, first)["status"] == "already_used"
    assert confirm(world, second)["status"] == "issued"


# ---------------------------------------------------------------- cancel and reschedule
def test_cancel_proposal_needs_the_patients_own_appointment(world):
    spec = tool_map(world)["propose_cancel"]
    assert run(spec.run(context(world, patient="98"), appointment_id=5))["error"] == "unknown_appointment"   # patient 98 does not own appointment 5
    assert run(spec.run(context(world), appointment_id=404))["error"] == "unknown_appointment"
    pid = run(spec.run(context(world), appointment_id=5))["proposal_id"]
    result = confirm(world, pid)
    assert result["structured"]["action"] == "cancel" and result["structured"]["params"] == {"appointment_id": 5}


def test_cancel_refused_when_the_appointment_is_gone_by_confirm_time(world):
    pid = run(tool_map(world)["propose_cancel"].run(context(world), appointment_id=5))["proposal_id"]
    with world.engine.begin() as c:
        c.execute(text("UPDATE portal_appointments SET status='cancelled' WHERE id=5"))
    assert confirm(world, pid)["status"] == "changed" and not issued(world)


def test_reschedule_checks_the_new_slot_ignoring_the_appointment_being_moved(world):
    spec = tool_map(world)["propose_reschedule"]
    own_time = run(spec.run(context(world), appointment_id=5, date_text=MONDAY, time_text="10:00"))   # its own time is free for itself
    assert "proposal_id" in own_time
    pid = run(spec.run(context(world), appointment_id=5, date_text=MONDAY, time_text="11:30"))["proposal_id"]
    result = confirm(world, pid)
    assert result["structured"]["action"] == "reschedule"
    assert result["structured"]["params"] == {"appointment_id": 5, "date": MONDAY, "time": "11:30"}
    assert run(spec.run(context(world, patient="98"), appointment_id=5, date_text=MONDAY, time_text="11:30"))["error"] == "unknown_appointment"


# ---------------------------------------------------------------- availability of the tools
def test_booking_tools_are_offered_only_in_portal_mode_with_a_hospital_database(world):
    portal = tool_map(world, portal_on=True)
    assert {"propose_book", "propose_reschedule", "propose_cancel"} <= set(portal)
    assert "confirm" not in portal                         # the model has no confirm tool
    assert not {"propose_book", "propose_reschedule", "propose_cancel"} & set(tool_map(world, portal_on=False))
    assert not {"propose_book", "propose_reschedule", "propose_cancel"} & {t.name for t in tools.build_tools(connector=HospitalConnector(""), portal_on=True)}


# ---------------------------------------------------------------- yes / no / fixed message (no model involved)
def test_yes_no_and_the_fixed_message_are_decided_by_the_server(world):
    pid = propose(world)["proposal_id"]
    assert run(proposals.direct_reply(world.state, "what about tomorrow?", patient_id=PATIENT, conversation_id=CONVERSATION, connector=world.connector)) is None
    no = run(proposals.direct_reply(world.state, "no", patient_id=PATIENT, conversation_id=CONVERSATION, connector=world.connector))
    assert no[1] is None and world.state["proposals"][pid]["closed"] == "declined"
    second = propose(world, time="11:30")["proposal_id"]
    fixed = run(proposals.direct_reply(world.state, proposals.confirm_message(second), patient_id=PATIENT, conversation_id=CONVERSATION, connector=world.connector))
    assert fixed[1]["type"] == "portal_action"
    third = propose(world, time="10:30")["proposal_id"]
    yes = run(proposals.direct_reply(world.state, "Yes.", patient_id=PATIENT, conversation_id=CONVERSATION, connector=world.connector))
    assert yes[1]["type"] == "portal_action" and world.state["proposals"][third]["used"] is True


def test_confirm_wording_follows_the_patients_language(world):
    roman = run(tool_map(world)["propose_book"].run(context(world, language="roman"), doctor_id=10, date_text=MONDAY, time_text="10:30"))
    text_roman, card = proposals.confirm_view(world.state["proposals"][roman["proposal_id"]])
    assert "Kya book kar doon" in text_roman and card["confirm_message"] == proposals.confirm_message(roman["proposal_id"])
    urdu = run(tool_map(world)["propose_book"].run(context(world, language="urdu"), doctor_id=10, date_text=MONDAY, time_text="11:30"))
    assert "کیا بک کر دوں" in proposals.confirm_view(world.state["proposals"][urdu["proposal_id"]])[0]


# ---------------------------------------------------------------- the whole chat (send_message, scripted model)
def tool_out(name, **args):
    return json.dumps({"action": "tool", "tool": name, "args": args})


def final_out(reply):
    return json.dumps({"action": "final", "reply": reply})


class Script:
    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), 0

    async def __call__(self, messages, **kwargs):
        self.calls += 1
        return {"text": self.outputs.pop(0), "usage": {"total_tokens": 1}, "provider": "fake", "model": "fake"}


@pytest.fixture()
def chat(world, monkeypatch):
    monkeypatch.setattr(api, "connector", world.connector)
    monkeypatch.setattr(settings, "AGENT_ENABLED", True)
    client = TestClient(app)
    client.__enter__()
    conversation = client.post("/api/v1/chat/sessions", json={"patient_id": PATIENT}).json()["id"]

    def send(text, *outputs):
        script = Script(*outputs)
        monkeypatch.setattr(api, "chat", script)
        response = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": PATIENT, "message": text, "portal_bridge": True})
        assert response.status_code == 200
        return response.json(), script
    yield world, send
    client.__exit__(None, None, None)


def test_chat_propose_then_typed_yes_issues_the_portal_action_without_the_model(chat):
    world, send = chat
    first, script = send("Book Dr. Sana Malik on 2026-11-30 at 10:30",
                         tool_out("propose_book", doctor_id=10, date_text=MONDAY, time_text="10:30"),
                         final_out({"type": "message", "message": "Booked for you!"}))     # a model that wrongly says "booked"
    assert first["structured"]["type"] == "confirm" and first["structured"]["proposal_id"]
    assert "Booked" not in first["answer"] and "Reply yes" in first["answer"]             # the text comes from the stored proposal, not from the model
    second, script = send("yes")
    assert script.calls == 0                                                              # no model call for the confirmation
    assert second["structured"]["type"] == "portal_action" and second["structured"]["action"] == "book"
    third, script = send("yes", final_out({"type": "message", "message": "Anything else?"}))   # a repeated yes goes to the model and cannot book
    assert third["structured"] is None or third["structured"]["type"] != "portal_action"


def test_chat_expired_proposal_then_yes_never_books(chat):
    world, send = chat
    send("Book Dr. Sana Malik on 2026-11-30 at 10:30",
         tool_out("propose_book", doctor_id=10, date_text=MONDAY, time_text="10:30"), final_out({"type": "message", "message": "ok"}))
    world.clock.after(601)
    reply, script = send("yes")
    assert script.calls == 0 and reply["structured"] is None and "expired" in reply["answer"].lower()


def test_chat_message_with_hours_and_no_tool_is_replaced(chat):
    _, send = chat
    invented = final_out({"type": "message", "message": "We are open 9:00 to 17:00 every day."})
    reply, script = send("What are your opening hours?", invented, invented)       # the first answer is sent back once (review re-ask); the model repeats it
    assert script.calls == 2 and "9:00" not in reply["answer"] and "don't have that information" in reply["answer"]


def test_chat_a_promise_without_a_lookup_is_sent_back_once_and_then_uses_the_tool(chat):
    """Spike finding `orthopedic`: "I can help you find..." and no tool call. The server asks again once; the tool result then drives the card."""
    _, send = chat
    reply, script = send("Is there a cardiology doctor?", final_out({"type": "message", "message": "Sure, I can help you find a cardiologist."}),
                         tool_out("find_doctors", specialty="cardiology"), final_out({"type": "message", "message": "Here you go."}))
    assert script.calls == 3 and reply["structured"]["type"] == "doctors" and reply["structured"]["doctors"][0]["name"] == "Dr. Sana Malik"


def test_chat_hours_from_the_tool_are_allowed(chat):
    _, send = chat
    reply, _ = send("What are your opening hours?", tool_out("get_hospital_info"), final_out({"type": "message", "message": "We are open 24 hours."}))
    assert reply["structured"]["type"] == "hospital"


# ---------------------------------------------------------------- doctors_on_date (which doctor is available on <date>, no specialty named)
def test_doctors_on_date_lists_doctors_with_free_slots_and_rejects_a_bad_date(world):
    tool = tool_map(world)["doctors_on_date"]
    found = run(tool.run(context(world), date_text=MONDAY))
    assert found["date"] == MONDAY and all(card["slots"] and card["date"] == MONDAY for card in found["doctors"])
    assert run(tool.run(context(world), date_text="december 5"))["error"] == "invalid_date"
    assert "doctors_on_date" not in {t.name for t in tools.build_tools(connector=HospitalConnector(""), portal_on=False)}

