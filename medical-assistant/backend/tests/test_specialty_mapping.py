"""Phase 6: symptom -> department routing decided by the server (app/specialty_mapping.py)."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

from app import specialty_mapping as sm
from app.query_understanding import CANONICAL_SYMPTOMS
from test_agent_guards import TRIAGE, chat_env, final  # noqa: F401  (chat_env is a fixture)

PORTAL_DEPARTMENTS = {"Cardiology", "Neurology", "Dermatology", "Gastroenterology", "Pulmonology", "Orthopedics", "General Medicine", "ENT", "Urology",
                      "Ophthalmology", "Gynecology", "Endocrinology", "Psychiatry", "Pediatrics", "Nephrology", "Dentistry"}
SAFE = {**TRIAGE, "possible_causes": ["Strain"], "follow_up_question": ""}


def test_every_canonical_symptom_has_a_row_and_every_row_uses_a_known_department():
    assert set(sm.SYMPTOM_SPECIALTIES) == CANONICAL_SYMPTOMS
    assert {d for row in sm.SYMPTOM_SPECIALTIES.values() for d in row} <= PORTAL_DEPARTMENTS


def test_routing_examples_order_and_cap():
    assert sm.specialties_for(["sore throat"]) == ["ENT", "General Medicine"]
    assert sm.specialties_for(["stomach pain", "headache"]) == ["Gastroenterology", "General Medicine", "Neurology"]      # de-duplicated, capped at 3
    assert sm.specialties_for(["fever"], ["child"]) == ["Pediatrics", "General Medicine"]
    assert sm.specialties_for(["back pain"], ["pregnant"])[0] == "Gynecology"
    assert sm.specialties_for(["something unlisted"]) == ["General Medicine"] and sm.specialties_for([]) == []


def test_mapped_cards_uses_the_first_department_that_has_doctors():
    class Finder:
        calls = []

        async def run(self, context, specialty):
            self.calls.append(specialty)
            return {"doctors": [{"id": 1, "name": "Dr. A", "slots": []}]} if specialty == "General Medicine" else {"doctors": []}
    finder = Finder()
    cards = asyncio.run(sm.mapped_cards(finder, None, ["ENT", "General Medicine", "Neurology"]))
    assert [c["name"] for c in cards] == ["Dr. A"] and finder.calls == ["ENT", "General Medicine"]


def test_a_failing_lookup_is_skipped_not_fatal():
    class Broken:
        async def run(self, context, specialty):
            raise RuntimeError("db down")
    assert asyncio.run(sm.mapped_cards(Broken(), None, ["ENT"])) == []


def test_server_table_attaches_the_mapped_doctor_even_if_the_model_asked_for_nothing(chat_env, monkeypatch):
    monkeypatch.setitem(sm.SYMPTOM_SPECIALTIES, "sore throat", ("Cardiology",))        # the portal fixture has Cardiology only
    script, send = chat_env(final(SAFE))                                              # the model never calls find_doctors
    s = send("I have had a sore throat for two days")["structured"]
    assert s["type"] == "medical" and s["doctors"][0]["name"] == "Dr. Sana Malik" and s["booking_enabled"] is True
    assert len(script.seen) == 1


def test_no_mapped_doctor_and_no_model_cards_means_no_doctor_section(chat_env):
    script, send = chat_env(final(SAFE))                                              # sore throat -> ENT / General Medicine: none in the fixture
    s = send("I have had a sore throat for two days")["structured"]
    assert s["type"] == "medical" and not s.get("doctors")


def test_an_emergency_never_gets_mapped_doctors(chat_env):
    script, send = chat_env(final(SAFE))
    s = send("severe chest pain and trouble breathing")["structured"]
    assert s["type"] == "emergency" and "doctors" not in s and script.seen == []
