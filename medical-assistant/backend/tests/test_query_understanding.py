"""Phase 1: language, intent and explicit-information extraction (English, Urdu, Roman Urdu)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from app import api
from app.query_understanding import extract_duration, normalize, understand


@pytest.mark.parametrize("text,language", [
    ("mujhy bemari k baray ma batain", "roman"), ("mujhe 2 din se bukhar hai", "roman"),
    ("مجھے دو دن سے بخار ہے", "urdu"), ("I have a headache", "english"),
])
def test_language_detection_of_the_three_styles(text, language):
    assert api.language_of(text) == language


@pytest.mark.parametrize("text,intent", [
    ("mujhy bemari k baray ma batain", "vague_medical"),
    ("I feel unwell", "vague_medical"),
    ("I have a headache", "symptom_report"),
    ("mujhe 2 din se bukhar hai", "symptom_report"),
    ("مجھے دو دن سے بخار ہے", "symptom_report"),
    ("what causes headache?", "general_medical_question"),
    ("what is diabetes?", "general_medical_question"),
    ("what disease do I have", "diagnosis_request"),
    ("explain my lab report", "record_explanation"),
    ("I need a cardiologist", "doctor_search"),
    ("crushing chest pain", "emergency_signal"),
    ("mere seene mein dard hai", "emergency_signal"),
    ("saans lene mein takleef", "emergency_signal"),
    ("my 3 month old baby has fever", "emergency_signal"),
    ("hello", "other"),
    ("Doctor, my daughter has had a fever since last night.", "symptom_report"),
])
def test_intent_classification(text, intent):
    assert understand(text).intent == intent


def test_only_stated_information_is_extracted_and_unknown_stays_unknown():
    u = understand("I have a headache")
    assert u.symptoms == ["headache"] and u.duration is None and u.severity is None and u.onset is None and u.context == []
    u = understand("severe headache since yesterday, suddenly started")
    assert (u.duration, u.severity, u.onset) == ("since yesterday", "severe", "sudden")
    u = understand("mujhy bemari k baray ma batain")
    assert u.symptoms == [] and u.duration is None


@pytest.mark.parametrize("text,duration", [
    ("for 2 days", "for 2 days"), ("2 din se", "2 din se"), ("دو دن سے", "دو دن سے"),
    ("kal raat se", "kal raat se"), ("since last night", "since last night"), ("a week", "a week"), ("teen hafte", "teen hafta"),
])
def test_duration_is_taken_from_the_patients_words(text, duration):
    assert extract_duration(text) == duration


def test_spelling_variants_are_normalised_for_matching_only():
    assert normalize("Mujhy BIMARI hai") == "mujhe bemari hai"
    assert understand("mujhay bukhaar hai").symptoms == ["fever"]
    assert understand("mujhe sardard hai").symptoms == ["headache"]


def test_context_flags_are_explicit_only():
    assert understand("my daughter has a cough").context == ["child"]
    assert understand("I have a cough").context == []
    assert "pregnant" in understand("I am pregnant and have back pain").context


def test_roman_urdu_and_urdu_breathing_difficulty_spellings_are_emergency_signals():
    """Real patient message: "mujhy kuch din sy sans leny ma duswari pesh arahi hai" was asked a clarification question instead of getting the emergency reply."""
    for text in ["mujhy kuch din sy sans leny ma duswari pesh arahi hai", "mujhe saans lene mein dikkat hai", "sans lene mein mushkil hai", "mujhe سانس لینے میں دشواری ہے"]:
        assert "breathing" in understand(text).emergency_signals, text
    assert not understand("meri saans theek hai").emergency_signals
