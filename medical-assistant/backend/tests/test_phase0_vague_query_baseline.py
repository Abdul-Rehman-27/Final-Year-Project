"""Phase 0 baseline (plan: CityHospital Medical Assistant Implementation Plan).

Reproduces the reported failure: a vague request ("mujhy bemari k baray ma batain") must get a plain conversational
message, never a medical card with causes, percentages or a follow_up_question. The fake model below behaves like the
model did in the supervisor example: it jumps straight to a medical assessment.

Status: these were xfail(strict=True) in phase 0 (they reproduced the bug). The phase 2 fix landed, the marker was removed on 2 Dec 2026,
and they are now ordinary regression tests.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json

import pytest
from fastapi.testclient import TestClient

from app import api
from app.main import app

VAGUE_ROMAN_URDU = "mujhy bemari k baray ma batain"
HEADACHE = "I have a headache"

EAGER_CARD = {"action": "final", "reply": {
    "type": "medical", "symptoms": ["bemari"], "condition": "Aap ko infection ho sakta hai",
    "possible_causes": [{"name": "Viral infection", "percent": 60}, {"name": "Flu", "percent": 30}],
    "quick_tips": ["**Aaram** karein"], "emergency": {"level": "not_emergency", "reason": ""},
    "follow_up_question": "Kya aap ko bukhar hai?"}}


async def eager_model(messages, max_tokens=700, json_mode=False, **_options):
    return {"text": json.dumps(EAGER_CARD), "usage": {}, "provider": "fake", "model": "fake"}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(api, "chat", eager_model)
    with TestClient(app) as c:
        yield c


def ask(client, text):
    conversation_id = client.post("/api/v1/chat/sessions", json={"patient_id": "p1"}).json()["id"]
    reply = client.post(f"/api/v1/chat/sessions/{conversation_id}/messages", json={"patient_id": "p1", "message": text})
    assert reply.status_code == 200
    return reply.json()


def assert_plain_message(body):
    structured = body["structured"]
    assert structured and structured["type"] == "message"
    assert structured["message"].strip()
    for banned in ("possible_causes", "follow_up_question", "quick_tips", "emergency", "doctors", "symptoms"):
        assert banned not in structured, banned
    assert "%" not in body["answer"]



def test_vague_roman_urdu_request_gets_only_a_conversational_message(client):
    assert_plain_message(ask(client, VAGUE_ROMAN_URDU))


def test_headache_alone_gets_a_conversational_message_not_a_card(client):
    assert_plain_message(ask(client, HEADACHE))
