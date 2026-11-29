"""Steps 4-5: typed book / reschedule / cancel through the portal bridge (the assistant only talks and relays; the portal writes).
Step 5 rules: a named doctor + time books at once (no yes / no); unclear -> ask; cancel-all confirms; a clear single cancel is immediate; unclear -> cards."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import api
from app.hospital_connector import HospitalConnector
from app.main import app
from test_hospital_connector import NOW, make_portal

PATIENT = "99"


async def fake_chat(messages, max_tokens=700, json_mode=False, **_options):
    if "Classify the patient's message" in messages[0]["content"]:
        return {"text": '{"intent": "other"}'}
    return {"text": '{"type": "message", "message": "MODEL ANSWER"}', "usage": {}, "provider": "fake", "model": "fake"}


def setup(monkeypatch, tmp_path, appointments=()):
    url, engine = make_portal(tmp_path)
    with engine.begin() as c:
        for row in appointments:
            c.execute(text("INSERT INTO portal_appointments (id, patient_id, doctor_id, starts_at, status, duration_minutes, token_no, booking_no, room_label, visit_status) VALUES "
                           "(:id, 99, 10, :at, :status, 30, :token, :booking, 'Room 4', 'scheduled')"), row)
    monkeypatch.setattr(api, "connector", HospitalConnector(url, now=lambda: NOW))
    monkeypatch.setattr(api, "chat", fake_chat)


def appt(id, at, token, status="confirmed"):
    return {"id": id, "at": at, "status": status, "token": token, "booking": f"APT-{id:04d}"}


class Chat:
    def __init__(self, client, bridge=True):
        self.client, self.bridge = client, bridge
        self.id = client.post("/api/v1/chat/sessions", json={"patient_id": PATIENT}).json()["id"]

    def say(self, message):
        reply = self.client.post(f"/api/v1/chat/sessions/{self.id}/messages", json={"patient_id": PATIENT, "message": message, "portal_bridge": self.bridge})
        assert reply.status_code == 200, reply.text
        return reply.json()

    def outcome(self, action_id, ok, data=None, code=None):
        return self.client.post(f"/api/v1/chat/sessions/{self.id}/action-result", json={"patient_id": PATIENT, "action_id": action_id, "ok": ok, "data": data, "code": code})


BOOK = "Book Dr. Sana Malik on 2026-11-30 at 10:30"
PORTAL_BOOKED = {"id": 7, "starts_at": "2026-11-30T05:30:00+00:00", "doctor_name": "Dr. Sana Malik", "department": "Cardiology", "token_no": "A025", "booking_no": "APT-0007", "room_label": "Room 4", "status": "confirmed", "patient": {"full_name": "Haroon Ijaz", "age": 22}}
THREE = [appt(1, "2026-11-30 05:30:00.000000", "A001"), appt(2, "2026-11-30 05:00:00.000000", "A002"), appt(3, "2026-12-01 05:00:00.000000", "A003")]


def test_doctor_and_time_book_at_once_without_yes_and_show_the_portals_token(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client)
        action = chat.say(BOOK)["structured"]                       # no "Shall I book it?" step
        assert action["type"] == "portal_action" and action["action"] == "book"
        assert action["params"] == {"doctor_id": 10, "date": "2026-11-30", "time": "10:30"}      # only ids and the chosen slot, never a patient id or token
        assert "patient" not in str(action).lower()
        done = chat.outcome(action["action_id"], True, PORTAL_BOOKED)
        assert done.status_code == 200
        body = done.json()
        assert body["structured"]["appointment"]["token_no"] == "A025" and body["structured"]["appointment"]["id"] == 7 and "A025" in body["answer"]
        assert body["structured"]["appointment"]["patient"] == {"name": "Haroon Ijaz", "age": 22} and body["structured"]["appointment"]["status"] == "confirmed"
        assert chat.outcome(action["action_id"], True, PORTAL_BOOKED).status_code == 409           # one request, one answer
        assert chat.say("yes")["answer"] == "MODEL ANSWER"                                         # a stray yes cannot book again


def test_a_doctor_without_a_time_asks_for_the_time_then_books_the_typed_time(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client)
        ask = chat.say("Book Dr. Sana Malik")
        assert ask["structured"]["type"] == "doctors" and ask["structured"]["doctors"][0]["slots"] and "Which time" in ask["answer"]
        action = chat.say("11:30")["structured"]
        assert action["type"] == "portal_action" and action["params"]["time"] == "11:30"
        assert action["params"]["date"] == ask["structured"]["doctors"][0]["date"]                 # the day that was shown


def test_a_day_without_a_time_shows_that_days_free_times_and_a_time_then_books(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client)
        shown = chat.say("Book Dr. Sana Malik on 2026-11-30")
        assert shown["structured"]["doctors"][0]["date"] == "2026-11-30" and shown["structured"]["doctors"][0]["slots"] == ["10:00", "10:30", "11:30"]
        action = chat.say("10:00")["structured"]
        assert action["params"] == {"doctor_id": 10, "date": "2026-11-30", "time": "10:00"}


def test_taken_time_offers_free_times_and_error_codes_are_shown(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, [appt(1, "2026-11-30 05:30:00.000000", "A001")])
    with TestClient(app) as client:
        chat = Chat(client)
        taken = chat.say(BOOK)                                    # 10:30 is already booked by the fixture appointment
        assert taken["structured"]["type"] == "doctors" and taken["structured"]["doctors"][0]["slots"] == ["10:00", "11:30"]
        action = chat.say("Book Dr. Sana Malik on 2026-11-30 at 11:30")["structured"]
        failed = chat.outcome(action["action_id"], False, code="SLOT_UNAVAILABLE").json()
        assert "SLOT_UNAVAILABLE" in failed["answer"] and "just taken" in failed["answer"]
        assert failed["structured"]["type"] == "doctors" and failed["structured"]["booking_enabled"] is True


def test_per_doctor_limit_shows_the_appointments_to_cancel_as_cards(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        chat = Chat(client)
        action = chat.say("Book Dr. Sana Malik on 2026-11-30 at 11:30")["structured"]
        failed = chat.outcome(action["action_id"], False, code="DOCTOR_LIMIT_REACHED").json()
        assert "3 appointments" in failed["answer"] and "12 hours" in failed["answer"]
        cards = failed["structured"]
        assert cards["type"] == "appointment_pick" and cards["action"] == "cancel" and [a["ref"] for a in cards["appointments"]] == ["APT-0002", "APT-0001", "APT-0003"]


def test_other_codes_and_timeouts_show_the_reason(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client)
        action = chat.say(BOOK)["structured"]
        assert "that time has already passed" in chat.outcome(action["action_id"], False, code="SLOT_IN_PAST").json()["answer"]
        action = chat.say(BOOK)["structured"]
        timed_out = chat.outcome(action["action_id"], False, code="NO_RESPONSE").json()
        assert "My appointments" in timed_out["answer"] and timed_out["structured"] is None


def test_cancel_with_one_appointment_is_immediate(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, [appt(1, "2026-11-30 05:30:00.000000", "A001")])
    with TestClient(app) as client:
        chat = Chat(client)
        action = chat.say("I want to cancel my appointment")["structured"]          # nothing else it could mean: no confirmation
        assert action["type"] == "portal_action" and action["action"] == "cancel" and action["params"] == {"appointment_id": 1}
        done = chat.outcome(action["action_id"], True, {"id": 1, "status": "cancelled"}).json()
        assert "cancelled" in done["answer"] and "10:30" in done["answer"]


def test_cancel_with_clear_details_is_immediate_and_unclear_shows_cards(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE + [appt(4, "2026-11-23 05:00:00.000000", "A004"), appt(5, "2026-12-07 05:00:00.000000", "A005", "cancelled")])
    with TestClient(app) as client:
        chat = Chat(client)
        cards = chat.say("cancel my appointment")["structured"]                    # three could be meant: tap one, no typing numbers
        assert cards["type"] == "appointment_pick" and [a["ref"] for a in cards["appointments"]] == ["APT-0002", "APT-0001", "APT-0003"]   # past / cancelled ones are not offered
        assert chat.say("cancel my appointment with Dr. Sana at 10:30")["structured"]["params"] == {"appointment_id": 1}
        assert chat.say("cancel the appointment on 2026-12-01")["structured"]["params"] == {"appointment_id": 3}
        assert chat.say("Cancel appointment APT-0002 with Dr. Sana Malik on 2026-11-30 at 10:00")["structured"]["params"] == {"appointment_id": 2}   # what a tapped card sends
        assert chat.say("cancel my token A003 appointment")["structured"]["params"] == {"appointment_id": 3}
        nothing = chat.say("cancel my appointment at 09:15")["structured"]          # matches nothing: never guess, show the cards
        assert nothing["type"] == "appointment_pick" and len(nothing["appointments"]) == 3
        assert chat.say("cancel my appointment with Dr. Nobody")["structured"]["type"] == "appointment_pick"


def test_cancel_all_asks_first_then_cancels_every_one(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        chat = Chat(client)
        ask = chat.say("cancel all my appointments")
        assert ask["structured"]["type"] == "confirm_cancel_all" and len(ask["structured"]["appointments"]) == 3
        assert "3" in ask["answer"] and "confirm" in ask["answer"].lower()
        action = chat.say("Yes, cancel all")["structured"]
        assert action["type"] == "portal_action" and action["action"] == "cancel_all" and action["params"] == {"appointment_ids": [2, 1, 3]}
        data = {"appointments": [{"id": 2, "starts_at": "2026-11-30T05:00:00+00:00", "doctor_name": "Dr. Sana Malik", "token_no": "A002", "booking_no": "APT-0002"}, {"id": 1, "starts_at": "2026-11-30T05:30:00+00:00", "doctor_name": "Dr. Sana Malik", "token_no": "A001", "booking_no": "APT-0001"}],
                "failed": [{"id": 3, "code": "APPOINTMENT_LOCKED"}]}
        done = chat.outcome(action["action_id"], False, data).json()
        assert "Cancelled 2 of 3" in done["answer"] and "no longer be changed" in done["answer"] and len(done["structured"]["appointments"]) == 2


def test_cancel_all_can_be_declined_and_can_be_narrowed_to_one_doctor_or_day(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        chat = Chat(client)
        chat.say("cancel all my appointments")
        reply = chat.say("No, keep them")
        assert reply["structured"] is None and "nothing was changed" in reply["answer"]
        narrowed = chat.say("cancel all my appointments on 2026-11-30")["structured"]
        assert narrowed["type"] == "confirm_cancel_all" and len(narrowed["appointments"]) == 2
        assert chat.say("yes")["structured"]["params"] == {"appointment_ids": [2, 1]}


def test_reschedule_asks_with_cards_and_moves_to_a_free_slot_of_the_same_doctor(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, [appt(1, "2026-11-30 05:30:00.000000", "A001")])
    with TestClient(app) as client:
        chat = Chat(client)
        ask = chat.say("Can I reschedule my appointment?")
        assert ask["structured"]["type"] == "doctors" and ask["structured"]["doctors"][0]["slots"] == ["10:00", "10:30", "11:30"]   # own booking does not block itself
        assert chat.say("Dec 1 9:00")["structured"]["type"] == "doctors"                         # Tuesday: nothing free
        confirm = chat.say("2026-11-30 11:30")
        assert confirm["structured"]["type"] == "confirm" and confirm["structured"]["action"] == "reschedule"
        action = chat.say("yes")["structured"]
        assert action["params"] == {"appointment_id": 1, "date": "2026-11-30", "time": "11:30"}
        done = chat.outcome(action["action_id"], True, {"id": 1, "starts_at": "2026-11-30T06:30:00+00:00", "doctor_name": "Dr. Sana Malik", "token_no": "A001", "booking_no": "APT-0001", "room_label": "Room 4"}).json()
        assert "has been moved" in done["answer"] and "11:30" in done["answer"] and "A001" in done["answer"]


def test_reschedule_with_several_shows_cards(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        cards = Chat(client).say("reschedule my appointment")["structured"]
        assert cards["type"] == "appointment_pick" and cards["action"] == "reschedule"


def test_roman_urdu_booking_is_direct_and_keeps_the_conversation_language(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client)
        go = chat.say("Mujhe Dr. Sana Malik ke saath appointment book karni hai, mujhe 2026-11-30 ko 10:00 par chahiye")
        assert go["structured"]["type"] == "portal_action"
        done = chat.outcome(go["structured"]["action_id"], True, {"id": 8, "starts_at": "2026-11-30T05:00:00+00:00", "token_no": "A010"}).json()
        assert done["language"] == "roman" and "book ho gayi" in done["answer"] and "A010" in done["answer"]


def test_without_the_portal_bridge_nothing_is_booked_and_without_a_connection_either(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        reply = Chat(client, bridge=False).say(BOOK)
        assert reply["structured"] is None or reply["structured"]["type"] not in ("confirm", "portal_action")
        monkeypatch.setattr(api, "connector", HospitalConnector("", now=lambda: NOW))
        reply = Chat(client).say(BOOK)
        assert reply["structured"] is None or reply["structured"]["type"] not in ("confirm", "portal_action")


def test_specialty_only_still_shows_cards_with_booking_enabled(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        reply = Chat(client).say("Book an appointment with a cardiologist")
        assert reply["structured"]["type"] == "doctors" and reply["structured"]["booking_enabled"] is True


def test_forged_action_id_is_refused(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        assert Chat(client).outcome("not-a-real-id", True, {"id": 1}).status_code == 409


def test_rename_and_delete_a_chat(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        chat = Chat(client)
        chat.say("hello")
        base = f"/api/v1/chat/sessions/{chat.id}"
        assert client.patch(base, json={"patient_id": PATIENT, "title": "  My   heart  "}).json()["title"] == "My heart"
        assert client.patch(base, json={"patient_id": "other", "title": "x"}).status_code == 404            # not theirs
        assert client.delete(base, params={"patient_id": "other"}).status_code == 404
        assert client.get(base, params={"patient_id": PATIENT}).json()["title"] == "My heart"
        assert client.delete(base, params={"patient_id": PATIENT}).status_code == 200
        assert client.get(base, params={"patient_id": PATIENT}).status_code == 404


def test_urdu_cancel_all_and_card_taps_stay_in_urdu(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        chat = Chat(client)
        ask = chat.say("میری تمام اپائنٹمنٹس منسوخ کریں")                         # plural «اپائنٹمنٹس» is understood
        assert ask["structured"]["type"] == "confirm_cancel_all" and ask["language"] == "urdu" and "تصدیق" in ask["answer"]
        assert chat.say("نہیں، رہنے دیں")["answer"] == "ٹھیک ہے، کوئی تبدیلی نہیں کی گئی۔"
        chat.say("میری تمام اپائنٹمنٹس منسوخ کریں")
        assert chat.say("جی، سب منسوخ کریں")["structured"]["params"] == {"appointment_ids": [2, 1, 3]}     # the Urdu confirm button
        cards = chat.say("میری اپائنٹمنٹ منسوخ کریں")
        assert cards["structured"]["type"] == "appointment_pick" and "منسوخ" in cards["answer"]
        tapped = chat.say("اپائنٹمنٹ APT-0001 منسوخ کریں — Dr. Sana Malik، 2026-11-30، 10:30")["structured"]   # what the Urdu card button sends
        assert tapped["action"] == "cancel" and tapped["params"] == {"appointment_id": 1}


def test_roman_urdu_card_taps_keep_roman_urdu_and_the_limit_cards_too(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, THREE)
    with TestClient(app) as client:
        chat = Chat(client)
        ask = chat.say("Mujhe Dr. Sana Malik ke saath appointment book karni hai, mujhe chahiye")      # doctor, no time: asks the time in Roman Urdu
        assert ask["language"] == "roman" and "kaun sa waqt" in ask["answer"]
        action = chat.say("Mujhe Dr. Sana Malik ke saath appointment book karni hai 2026-11-30 ko 11:30 par")["structured"]
        failed = chat.outcome(action["action_id"], False, code="DOCTOR_LIMIT_REACHED").json()
        assert failed["language"] == "roman" and "12 ghanton" in failed["answer"] and failed["structured"]["type"] == "appointment_pick"
        tapped = chat.say("Appointment APT-0002 cancel karein — Dr. Sana Malik, 2026-11-30, 10:00")      # the Roman card button: detected as English text, but the chat is Roman
        assert tapped["structured"]["params"] == {"appointment_id": 2}
        done = chat.outcome(tapped["structured"]["action_id"], True, {"id": 2, "starts_at": "2026-11-30T05:00:00+00:00", "doctor_name": "Dr. Sana Malik"}).json()
        assert done["language"] == "roman" and "cancel ho gayi" in done["answer"]


def test_greetings_and_long_clinical_text_do_not_call_the_intent_model(monkeypatch, tmp_path):
    """Option 2: fewer model calls. Rules-first stays; the model is only asked about messages the rules cannot place."""
    import asyncio
    setup(monkeypatch, tmp_path)
    calls = []

    async def spy(text, **options):
        calls.append(text)
        return "other"
    monkeypatch.setattr(api, "classify_intent", spy)
    clinical = "A 45-year-old male visits with " + "tiredness and blurred vision for months. " * 12
    for text in ("hi", "Hello!", "thanks", "hye", clinical, "i have fever"):
        asyncio.run(api.connector_reply(text, "english", "3", {}))
    assert calls == []                                                   # none of these needs the model
    asyncio.run(api.connector_reply("what are your visiting arrangements", "english", "3", {}))
    assert len(calls) == 1                                               # a message the rules cannot place still asks it
    assert api.needs_intent_model("thanks bye") is False and api.needs_intent_model("how do I reach the cardiology wing") is True
