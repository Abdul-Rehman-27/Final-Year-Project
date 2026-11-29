"""Phase 2: the read-only tools and the reply assembler."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MEDICAL_ASSISTANT_DB", str(Path(tempfile.mkdtemp()) / "test.sqlite3"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent import AgentContext, ToolCall, clean_args
from app.hospital_connector import HospitalConnector
from app import tools
from app.tools import assemble_reply, build_tools, matches_specialty
from test_hospital_connector import NOW, make_portal

CTX = AgentContext(patient_id="99", conversation_id="c1")


def tools_for(tmp_path, portal_on=True, local=None):
    url, engine = make_portal(tmp_path)
    return {t.name: t for t in build_tools(connector=HospitalConnector(url, now=lambda: NOW), portal_on=portal_on, local_doctors=local)}, engine


def run(tool, **args):
    return asyncio.run(tool.run(CTX, **args))


def test_matches_specialty_by_stem():
    assert matches_specialty("cardiology", "Cardiology", "Cardiologist")
    assert matches_specialty("Cardiologist", "Cardiology", "")
    assert not matches_specialty("dermatology", "Cardiology", "Cardiologist")
    assert not matches_specialty("", "Cardiology")
    assert not matches_specialty("a", "Cardiology")


def test_find_doctors_returns_cards_with_next_free_day(tmp_path):
    tools, _ = tools_for(tmp_path)
    cards = run(tools["find_doctors"], specialty="cardiology")["doctors"]
    assert [c["name"] for c in cards] == ["Dr. Sana Malik"]
    assert cards[0]["date"] == "2026-11-30" and cards[0]["slots"] == ["10:00", "10:30", "11:30"] and cards[0]["room"] == "Room 4"
    assert run(tools["find_doctors"], specialty="neurology")["doctors"] == []


def test_get_slots_and_next_slots(tmp_path):
    tools, _ = tools_for(tmp_path)
    assert run(tools["get_slots"], doctor_id=10, date_text="2026-11-30")["doctor"]["slots"] == ["10:00", "10:30", "11:30"]
    assert run(tools["get_slots"], doctor_id=10, date_text="30-11-2026")["error"] == "invalid_date"
    assert run(tools["get_slots"], doctor_id=999, date_text="2026-11-30")["error"] == "unknown_doctor"
    assert run(tools["next_slots"], doctor_id=10)["doctor"]["date"] == "2026-11-30"
    assert run(tools["next_slots"], doctor_id=12)["error"] == "unknown_doctor"   # an inactive doctor is not bookable


def test_hospital_info(tmp_path):
    tools, _ = tools_for(tmp_path)
    assert run(tools["get_hospital_info"])["hospital"]["emergency_number"] == "021-555-0100"


def test_my_appointments_only_for_the_server_patient(tmp_path):
    from sqlalchemy import text
    tools, engine = tools_for(tmp_path)
    with engine.begin() as c:
        c.execute(text("INSERT INTO portal_appointments VALUES (1, 99, 10, '2026-11-30 05:00:00', 'confirmed', 30, 'C-01', 'APT-0001', 'Room 4', 'scheduled', NULL)"))
        c.execute(text("INSERT INTO portal_appointments VALUES (2, 55, 10, '2026-11-30 06:00:00', 'confirmed', 30, 'C-02', 'APT-0002', 'Room 4', 'scheduled', NULL)"))
    spec = tools["my_appointments"]
    assert clean_args(spec, {"patient_id": "55"}) == ({}, 1)          # an id from the model is dropped before the tool runs
    assert [a["id"] for a in run(spec)["appointments"]] == [1]         # only the patient the server supplied


def test_record_tools_are_not_offered_in_standalone_mode(tmp_path):
    tools, _ = tools_for(tmp_path, portal_on=False)
    assert "my_appointments" not in tools and {"find_doctors", "get_slots", "next_slots", "get_hospital_info"} <= set(tools)


def test_standalone_without_connector_uses_the_local_table():
    rows = [{"id": "d1", "name": "Dr. Local", "specialty": "Cardiology", "hospital": "Test Hospital", "availability": ["Mon 10:00", "Tue 11:00"]}]
    tools = {t.name: t for t in build_tools(connector=HospitalConnector(""), portal_on=False, local_doctors=lambda q: rows)}
    assert set(tools) == {"find_doctors"}                                # nothing that needs the hospital database
    card = run(tools["find_doctors"], specialty="cardiology")["doctors"][0]
    assert card["name"] == "Dr. Local" and card["slots"] == ["Mon 10:00", "Tue 11:00"] and card["date"] == ""


def triage(level="see_doctor_soon"):
    return {"type": "medical", "symptoms": ["chest pain"], "condition": "x", "possible_causes": [], "quick_tips": [], "emergency": {"level": level, "reason": ""}, "follow_up_question": ""}


CARD = {"id": 10, "name": "Dr. Sana Malik", "department": "Cardiology", "specialty": "Cardiologist", "date": "2026-11-30", "slots": ["10:00"], "room": "R"}


def test_assembler_attaches_cards_to_triage_and_never_to_an_emergency():
    calls = [ToolCall("find_doctors", True, {"doctors": [CARD]})]
    out = assemble_reply(triage(), calls, portal_on=True)
    assert out["type"] == "medical" and out["doctors"] == [CARD] and out["booking_enabled"] is True
    assert "doctors" not in assemble_reply(triage("emergency"), calls, portal_on=True)


def test_assembler_message_replies_and_failed_tools():
    calls = [ToolCall("get_slots", True, {"doctor": CARD}), ToolCall("find_doctors", False)]
    out = assemble_reply({"type": "message", "message": "Here you go"}, calls, portal_on=False)
    assert out["type"] == "doctors" and out["doctors"] == [CARD] and out["booking_enabled"] is False
    assert assemble_reply({"type": "message", "message": "hi"}, [ToolCall("find_doctors", True, {"error": "x"})], True) == {"type": "message", "message": "hi"}
    hospital = assemble_reply({"type": "message", "message": "Open 24h"}, [ToolCall("get_hospital_info", True, {"hospital": {"name": "H"}})], True)
    assert hospital["type"] == "hospital" and hospital["hospital"]["name"] == "H"


# ---------------------------------------------------------------- spike fixes (29 Nov 2026, second spike round)
def test_rules_carry_the_spike_fixes():
    rules = tools.AGENT_RULES
    assert "from your own knowledge" in rules and "call get_hospital_info first" in rules        # no invented hours / facts
    assert "Do not ask for the specialty first" in rules                                           # a named doctor goes to find_doctors
    assert "Never write that you are checking" in rules                                            # no "I'm checking the schedule"
    assert "Do not give medicine doses" in rules and "never Devanagari" in rules


def test_ungrounded_facts_guard():
    from app.agent import ToolCall
    message = lambda text: {"type": "message", "message": text}
    assert tools.ungrounded_facts(message("We are open 9:00 to 17:00."), [])
    assert tools.ungrounded_facts(message("Open 24 hours, call 021-111-222"), [])
    assert not tools.ungrounded_facts(message("Open 24 hours"), [ToolCall("get_hospital_info", True, {"hospital": {}})])
    assert tools.ungrounded_facts(message("Open 24 hours"), [ToolCall("get_hospital_info", False)])      # a failed tool grounds nothing
    assert not tools.ungrounded_facts(message("Hello, how can I help?"), [])
    assert not tools.ungrounded_facts({"type": "medical", "condition": "see a doctor within 24 hours"}, [])   # advice in a medical reply is not a hospital fact
