"""Phase 6b: book / change / cancel through the portal bridge, driven by the agent with a scripted model.
The typed-booking parser of steps 4-5 is gone. What is tested here: the agent proposes, the patient's typed yes issues the portal action (no model call),
and the portal's outcome is worded from the portal's own answer (token card, error codes, same-doctor limit cards, cancel-all outcome, Roman Urdu)."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import api, tools
from app.core import settings
from app.hospital_connector import HospitalConnector
from app.main import app
from test_hospital_connector import NOW, make_portal

PATIENT = "99"


def tool_out(name, **args):
    return json.dumps({"action": "tool", "tool": name, "args": args})


def final_out(message):
    return json.dumps({"action": "final", "reply": {"type": "message", "message": message}})


class Script:
    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), 0

    async def __call__(self, messages, **kwargs):
        self.calls += 1
        return {"text": self.outputs.pop(0), "usage": {"total_tokens": 1}, "provider": "fake", "model": "fake"}


def setup(monkeypatch, tmp_path, appointments=()):
    url, engine = make_portal(tmp_path)
    with engine.begin() as c:
        for row in appointments:
            c.execute(text("INSERT INTO portal_appointments (id, patient_id, doctor_id, starts_at, status, duration_minutes, token_no, booking_no, room_label, visit_status) VALUES "
                           "(:id, 99, 10, :at, :status, 30, :token, :booking, 'Room 4', 'scheduled')"), row)
    monkeypatch.setattr(api, "connector", HospitalConnector(url, now=lambda: NOW))
    monkeypatch.setattr(settings, "AGENT_ENABLED", True)


def appt(id, at, token, status="confirmed"):
    return {"id": id, "at": at, "status": status, "token": token, "booking": f"APT-{id:04d}"}


class Chat:
    def __init__(self, client, monkeypatch, bridge=True):
        self.client, self.mp, self.bridge = client, monkeypatch, bridge
        self.id = client.post("/api/v1/chat/sessions", json={"patient_id": PATIENT}).json()["id"]

    def say(self, message, *outputs):
        script = Script(*outputs)
        self.mp.setattr(api, "chat", script)
        reply = self.client.post(f"/api/v1/chat/sessions/{self.id}/messages", json={"patient_id": PATIENT, "message": message, "portal_bridge": self.bridge})
        assert reply.status_code == 200, reply.text
        self.script = script
        return reply.json()

    def outcome(self, action_id, ok, data=None, code=None):
        return self.client.post(f"/api/v1/chat/sessions/{self.id}/action-result", json={"patient_id": PATIENT, "action_id": action_id, "ok": ok, "data": data, "code": code})

    def book(self, time="10:30", date="2026-11-30"):
        """propose_book (scripted model) then the patient's typed yes. Returns the portal_action card."""
        proposal = self.say(f"Book Dr. Sana Malik on {date} at {time}", tool_out("propose_book", doctor_id=10, date_text=date, time_text=time), final_out("ok"))
        assert proposal["structured"]["type"] == "confirm", proposal
        yes = self.say("yes")
        assert self.script.calls == 0                                   # the confirmation never reaches the model
        return yes["structured"]


PORTAL_BOOKED = {"id": 7, "starts_at": "2026-11-30T05:30:00+00:00", "doctor_name": "Dr. Sana Malik", "department": "Cardiology", "token_no": "A025", "booking_no": "APT-0007", "room_label": "Room 4", "status": "confirmed",
                 "patient": {"full_name": "Haroon Ijaz", "age": 22}}
THREE = [appt(1, "2026-11-30 05:30:00.000000", "A001"), appt(2, "2026-11-30 05:00:00.000000", "A002"), appt(3, "2026-12-01 05:00:00.000000", "A003")]


def test_book_then_the_portals_answer_gives_the_token_card(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        action = chat.book()
        assert action["type"] == "portal_action" and action["action"] == "book" and action["params"] == {"doctor_id": 10, "date": "2026-11-30", "time": "10:30"}
        done = chat.outcome(action["action_id"], True, PORTAL_BOOKED).json()
        assert done["structured"]["type"] == "appointment" and done["structured"]["appointment"]["token_no"] == "A025"
        assert done["structured"]["appointment"]["patient"] == {"name": "Haroon Ijaz", "age": 22} and "A025" in done["answer"] and "APT-0007" in done["answer"]
        assert chat.outcome(action["action_id"], True, PORTAL_BOOKED).status_code == 409          # one request, one outcome


def test_declining_the_proposal_issues_nothing(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        chat.say(f"Book Dr. Sana Malik on 2026-11-30 at 10:30", tool_out("propose_book", doctor_id=10, date_text="2026-11-30", time_text="10:30"), final_out("ok"))
        no = chat.say("no")
        assert chat.script.calls == 0 and (no["structured"] is None or no["structured"]["type"] != "portal_action")
        later = chat.say("yes", final_out("Anything else?"))                                     # the declined proposal cannot be confirmed afterwards
        assert later["structured"] is None or later["structured"]["type"] != "portal_action"


def test_taken_slot_and_other_portal_codes_are_explained(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, [appt(1, "2026-11-30 05:30:00.000000", "A001")])
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        busy = chat.say(BOOK := "Book Dr. Sana Malik on 2026-11-30 at 10:30", tool_out("propose_book", doctor_id=10, date_text="2026-11-30", time_text="10:30"), final_out("sorry"))
        assert busy["structured"]["type"] == "doctors" and busy["structured"]["doctors"][0]["slots"] == ["10:00", "11:30"]      # 10:30 is taken: free times, no proposal
        action = chat.book("11:30")
        failed = chat.outcome(action["action_id"], False, code="SLOT_UNAVAILABLE").json()
        assert "SLOT_UNAVAILABLE" in failed["answer"] and "just taken" in failed["answer"]
        assert failed["structured"]["type"] == "doctors" and failed["structured"]["booking_enabled"] is True
        action = chat.book("11:30")
        assert "that time has already passed" in chat.outcome(action["action_id"], False, code="SLOT_IN_PAST").json()["answer"]
        action = chat.book("11:30")
        timed_out = chat.outcome(action["action_id"], False, code="NO_RESPONSE").json()
        assert "My appointments" in timed_out["answer"] and timed_out["structured"] is None


def test_per_doctor_limit_shows_the_appointments_to_cancel_as_cards(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        action = chat.book("11:30")
        failed = chat.outcome(action["action_id"], False, code="DOCTOR_LIMIT_REACHED").json()
        assert "3 appointments" in failed["answer"] and "12 hours" in failed["answer"]
        cards = failed["structured"]
        assert cards["type"] == "appointment_pick" and cards["action"] == "cancel" and [a["ref"] for a in cards["appointments"]] == ["APT-0002", "APT-0001", "APT-0003"]


def test_cancel_one_appointment_needs_the_typed_yes(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, [appt(1, "2026-11-30 05:30:00.000000", "A001")])
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        ask = chat.say("Please cancel my appointment", tool_out("my_appointments"), tool_out("propose_cancel", appointment_id=1), final_out("ok"))
        assert ask["structured"]["type"] == "confirm" and ask["structured"]["action"] == "cancel"
        action = chat.say("yes")["structured"]
        assert action["type"] == "portal_action" and action["action"] == "cancel" and action["params"] == {"appointment_id": 1}
        done = chat.outcome(action["action_id"], True, {"id": 1, "starts_at": "2026-11-30T05:30:00+00:00", "doctor_name": "Dr. Sana Malik"}).json()
        assert done["structured"]["type"] == "appointment" and done["structured"]["action"] == "cancel"


def test_cancel_all_asks_first_then_cancels_every_one(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        ask = chat.say("cancel all my appointments", tool_out("propose_cancel_all"), final_out("ok"))
        assert ask["structured"]["type"] == "confirm_cancel_all" and len(ask["structured"]["appointments"]) == 3
        assert "3" in ask["answer"] and "confirm" in ask["answer"].lower()
        action = chat.say("Yes, cancel all")["structured"]                                     # the card's Yes button sends this typed text
        assert chat.script.calls == 0 and action["type"] == "portal_action" and action["action"] == "cancel_all"
        assert sorted(action["params"]["appointment_ids"]) == [1, 2, 3]
        data = {"appointments": [{"id": 2, "starts_at": "2026-11-30T05:00:00+00:00", "doctor_name": "Dr. Sana Malik", "token_no": "A002", "booking_no": "APT-0002"},
                                 {"id": 1, "starts_at": "2026-11-30T05:30:00+00:00", "doctor_name": "Dr. Sana Malik", "token_no": "A001", "booking_no": "APT-0001"}],
                "failed": [{"id": 3, "code": "APPOINTMENT_LOCKED"}]}
        done = chat.outcome(action["action_id"], False, data).json()
        assert "Cancelled 2 of 3" in done["answer"] and "no longer be changed" in done["answer"] and len(done["structured"]["appointments"]) == 2


def test_cancel_all_with_no_appointments_proposes_nothing(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        reply = chat.say("cancel all my appointments", tool_out("propose_cancel_all"), final_out("You have no upcoming appointments."))
        assert reply["structured"]["type"] == "message" and "confirm" not in reply["structured"]["type"]


def test_reschedule_needs_the_typed_yes_and_keeps_the_doctor(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, [appt(1, "2026-11-30 05:30:00.000000", "A001")])
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        ask = chat.say("Move my appointment to 2026-11-30 at 11:30", tool_out("propose_reschedule", appointment_id=1, date_text="2026-11-30", time_text="11:30"), final_out("ok"))
        assert ask["structured"]["type"] == "confirm" and ask["structured"]["action"] == "reschedule"
        action = chat.say("yes")["structured"]
        assert action["action"] == "reschedule" and action["params"] == {"appointment_id": 1, "date": "2026-11-30", "time": "11:30"}


def test_roman_urdu_keeps_the_conversation_language_through_the_outcome(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    monkeypatch.setattr(api, "language_is_unclear", lambda text: False)     # the word counts decide; no model call for the language
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        ask = chat.say("Mujhe Dr. Sana Malik ke saath appointment book karni hai, mujhe 2026-11-30 ko 10:00 par chahiye", tool_out("propose_book", doctor_id=10, date_text="2026-11-30", time_text="10:00"), final_out("ok"))
        assert ask["language"] == "roman" and ask["structured"]["type"] == "confirm"
        go = chat.say("haan")
        assert go["structured"]["type"] == "portal_action" and go["language"] == "roman"
        done = chat.outcome(go["structured"]["action_id"], True, {"id": 8, "starts_at": "2026-11-30T05:00:00+00:00", "token_no": "A010"}).json()
        assert done["language"] == "roman" and "book ho gayi" in done["answer"] and "A010" in done["answer"]


def test_without_the_portal_bridge_no_booking_tool_is_offered(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    names = {t.name for t in tools.build_tools(connector=api.connector, portal_on=False)}
    assert not names & {"propose_book", "propose_reschedule", "propose_cancel", "propose_cancel_all", "my_appointments"}
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch, bridge=False)
        reply = chat.say(f"Book Dr. Sana Malik on 2026-11-30 at 10:30", tool_out("propose_book", doctor_id=10, date_text="2026-11-30", time_text="10:30"), final_out("Booking is done from the doctor card."))
        assert reply["structured"] is None or reply["structured"]["type"] not in ("confirm", "portal_action")


def test_forged_action_id_is_refused(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        assert Chat(client, monkeypatch).outcome("not-a-real-id", True, {"id": 1}).status_code == 409


def test_rename_and_delete_a_chat(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client, monkeypatch)
        chat.say("hello", final_out("Hello!"))
        base = f"/api/v1/chat/sessions/{chat.id}"
        assert client.patch(base, json={"patient_id": PATIENT, "title": "  My   heart  "}).json()["title"] == "My heart"
        assert client.patch(base, json={"patient_id": "other", "title": "x"}).status_code == 404            # not theirs
        assert client.delete(base, params={"patient_id": "other"}).status_code == 404
        assert client.get(base, params={"patient_id": PATIENT}).json()["title"] == "My heart"
        assert client.delete(base, params={"patient_id": PATIENT}).status_code == 200
        assert client.get(base, params={"patient_id": PATIENT}).status_code == 404


def test_clock_times_are_shown_with_am_pm():
    from app import portal_flow
    assert [portal_flow.clock12(t) for t in ("00:15", "09:05", "12:00", "13:30", "23:59", "bad")] == ["12:15 AM", "9:05 AM", "12:00 PM", "1:30 PM", "11:59 PM", "bad"]
    assert "2:30 PM" in portal_flow.when_text("2026-12-01", "14:30", "english")
    assert "2:30 PM" in " ".join(portal_flow.detail_lines("english", "Dr. A", "Cardiology", "2026-12-01", "14:30", ""))


def test_cards_with_no_slots_never_ask_the_patient_to_pick_a_time():
    from app import api
    assert "no free slots" in api.NO_SLOTS_MESSAGE["english"].lower() and set(api.NO_SLOTS_MESSAGE) == {"english", "urdu", "roman"}
