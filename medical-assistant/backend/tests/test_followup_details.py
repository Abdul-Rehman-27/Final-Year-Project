"""Follow-up questions before an assessment, the evidence ("why") behind each possible cause, and the recommended specialty."""
import pytest

from app import api, grounding, medical_safety
from app.agent import ToolCall
from app.core import settings


@pytest.fixture(autouse=True)
def details_on(monkeypatch):
    monkeypatch.setattr(settings, "MEDICAL_FOLLOWUP_DETAILS", True)


def run(state, text, language="english"):
    return medical_safety.assess_turn(text, language, state)


def test_symptom_then_duration_then_details_then_assessment():
    state = {}
    first = run(state, "I have a headache")
    assert first.mode == "message" and "How long" in first.reply["message"]
    second = run(state, "2 days")
    assert second.mode == "message" and "blurred vision" in second.reply["message"] and "mild, moderate or severe" in second.reply["message"]
    third = run(state, "moderate, and some vomiting")
    assert third.mode == "medical"
    assert "moderate, and some vomiting" in third.note and "2 days" in third.note


def test_no_is_a_complete_answer_and_nothing_is_asked_twice():
    state = {}
    run(state, "I have fever")
    run(state, "since yesterday")
    final = run(state, "no")
    assert final.mode == "medical"


def test_details_are_skipped_when_severity_and_several_symptoms_are_given():
    state = {}
    decision = run(state, "I have a severe headache and fever since 2 days")
    assert decision.mode == "medical"


@pytest.mark.parametrize("language, word", [("urdu", "شدید"), ("roman", "shadeed")])
def test_the_details_question_is_in_the_patients_language(language, word):
    ctx = {**medical_safety.new_context(), "symptoms": ["cough"], "duration": "3 days"}
    assert word in medical_safety.details_question(ctx, language)


def test_causes_carry_their_evidence_and_the_specialty_is_validated():
    reply = api.parse_structured_reply(
        '{"type": "medical", "symptoms": ["fever", "body aches"], "condition": "fever for 3 days", '
        '"possible_causes": [{"name": "Viral fever", "why": "fever with body aches for 3 days"}, {"name": "Dengue", "why": "high fever and body aches"}], '
        '"quick_tips": ["**rest**"], "recommended_specialty": "general medicine", "emergency": {"level": "see_doctor_soon", "reason": "x"}}')
    assert reply["possible_causes"] == ["Viral fever", "Dengue"]
    assert reply["cause_evidence"][0] == {"name": "Viral fever", "why": "fever with body aches for 3 days"}
    assert reply["recommended_specialty"] == "General Medicine"
    text = api.structured_to_text(reply, "english")
    assert "Viral fever (fever with body aches for 3 days)" in text and "Recommended specialist: General Medicine" in text
    assert "recommended_specialty" not in api.parse_structured_reply('{"type": "medical", "symptoms": ["x"], "recommended_specialty": "Astrology"}')


def test_grounding_drops_the_reason_of_a_dropped_cause_and_any_dose():
    reply = {"type": "medical", "symptoms": ["headache"], "condition": "", "possible_causes": ["Migraine", "Tension headache"],
             "cause_evidence": [{"name": "Migraine", "why": "one-sided pain with nausea"}, {"name": "Tension headache", "why": "take 500 mg paracetamol"}],
             "quick_tips": [], "emergency": {"level": "not_emergency", "reason": ""}}
    out = grounding.ground(reply, [], False, "english")
    assert out["cause_evidence"] == [{"name": "Migraine", "why": "one-sided pain with nausea"}]
    evidence = [ToolCall("search_medical_knowledge", True, {"matches": [{"title": "Migraine", "url": "https://medlineplus.gov/migraine.html", "source": "MedlinePlus",
                                                                          "excerpts": ["migraine causes headache with nausea"]}]})]
    out = grounding.ground(reply, evidence, True, "english")
    assert out["possible_causes"] == ["Migraine"] and [e["name"] for e in out["cause_evidence"]] == ["Migraine"]


def test_without_the_knowledge_base_urdu_replies_keep_their_causes():
    reply = {"type": "medical", "symptoms": ["بخار"], "condition": "", "possible_causes": ["وائرل بخار"], "cause_evidence": [{"name": "وائرل بخار", "why": "تین دن سے بخار"}],
             "quick_tips": [], "emergency": {"level": "not_emergency", "reason": ""}}
    out = grounding.ground(reply, [], False, "urdu")
    assert out["possible_causes"] == ["وائرل بخار"] and out["cause_evidence"]
