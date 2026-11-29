import os
import sys
import tempfile
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient

from app import api, recommend
from app.hospital_connector import HospitalConnector
from app.main import app
from app.rag.retrieve import retrieve
from test_hospital_connector import NOW, make_portal

CALL1 = {"text": '{"condition": "Coronary artery disease", "specialty": "Cardiology"}'}
state = {"call1": CALL1, "calls": 0}


async def fake_chat(messages, max_tokens=700, json_mode=False, **_options):
    system = messages[0]["content"]
    if "clinical triage helper" in system:
        state["calls"] += 1
        if state["call1"] is None:
            raise RuntimeError("model down")
        return state["call1"]
    if "Classify the patient's message" in system:
        return {"text": '{"intent": "other"}'}
    return {"text": '{"type": "message", "message": "MODEL ANSWER"}', "usage": {}, "provider": "fake", "model": "fake"}


def setup(monkeypatch, tmp_path, call1=CALL1):
    url, _ = make_portal(tmp_path)
    monkeypatch.setattr(api, "connector", HospitalConnector(url, now=lambda: NOW))
    monkeypatch.setattr(api, "chat", fake_chat)
    state.update(call1=call1, calls=0)


def conversation(client):
    return client.post("/api/v1/chat/sessions", json={"patient_id": "1"}).json()["id"]


def say(client, cid, text):
    reply = client.post(f"/api/v1/chat/sessions/{cid}/messages", json={"patient_id": "1", "message": text})
    assert reply.status_code == 200
    return reply.json()


def test_retrieval_matches_english_urdu_and_roman_urdu():
    assert retrieve("chest pain")[0]["entry"]["specialty"] == "Cardiology"
    assert retrieve("Coronary Artery Disease")[0]["entry"]["specialty"] == "Cardiology"
    assert retrieve("seene mein dard")[0]["entry"]["specialty"] == "Cardiology"
    assert retrieve("سینے میں درد")[0]["entry"]["specialty"] == "Cardiology"
    assert retrieve("skin rash")[0]["entry"]["specialty"] == "Dermatology"
    assert retrieve("child fever")[0]["entry"]["specialty"] == "Pediatrics"


def test_recommendation_request_detection():
    assert recommend.is_recommendation_request("which doctor do you recommend")
    assert recommend.is_recommendation_request("mujhe bukhar hai kis doctor ko dikhaun")
    assert not recommend.is_recommendation_request("which doctor has a free slot at 11:30 AM")
    assert not recommend.is_recommendation_request("book an appointment with a cardiologist")


def test_recommends_real_doctor_from_earlier_symptoms(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        cid = conversation(client)
        say(client, cid, "I have chest pain and shortness of breath since last night")
        reply = say(client, cid, "which doctor do you recommend")
    card = reply["structured"]
    assert card["type"] == "doctors" and card["recommendation"]["specialty"] == "Cardiology" and card["recommendation"]["source"] == "rag"
    assert card["doctors"][0]["name"] == "Dr. Sana Malik" and card["doctors"][0]["slots"]
    assert "Cardiology" in reply["answer"] and "emergency" in reply["answer"].lower()


def test_falls_back_to_knowledge_base_when_the_model_is_down(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, call1=None)
    with TestClient(app) as client:
        cid = conversation(client)
        say(client, cid, "mere seene mein dard hai")
        reply = say(client, cid, "kis doctor ko dikhaun")
    assert reply["structured"]["recommendation"]["specialty"] == "Cardiology" and reply["structured"]["recommendation"]["source"] == "rules"


def test_missing_specialty_lists_available_doctors_honestly(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path, call1={"text": '{"condition": "Eczema", "specialty": "Dermatology"}'})
    with TestClient(app) as client:
        cid = conversation(client)
        say(client, cid, "I have a skin rash with itching")
        reply = say(client, cid, "which doctor should I see")
    assert reply["structured"]["recommendation"]["specialty"] == "Dermatology"
    assert "no Dermatology doctor" in reply["answer"] and reply["structured"]["doctors"]


def test_asks_for_symptoms_when_there_is_no_context(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        reply = say(client, conversation(client), "which doctor do you recommend")
    assert reply["structured"] is None and "symptoms" in reply["answer"].lower() and state["calls"] == 0


def test_free_slot_question_is_not_treated_as_a_recommendation(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    with TestClient(app) as client:
        reply = say(client, conversation(client), "which doctor has a free slot on Monday")
    assert "recommendation" not in (reply["structured"] or {}) and state["calls"] == 0
