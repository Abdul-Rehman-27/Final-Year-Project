"""Phase 5: grounding rules (app/grounding.py) and the margin rule of the knowledge service. Fixture text is synthetic."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MEDICAL_ASSISTANT_DB", str(Path(tempfile.mkdtemp()) / "test.sqlite3"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

from app import grounding
from app.agent import ToolCall

EVIDENCE_CALL = ToolCall(name="search_medical_knowledge", ok=True, result={"matches": [{
    "source_id": "S1", "title": "Headache", "url": "https://medlineplus.gov/headache.html", "source": "MedlinePlus.gov", "for_query": "headache",
    "excerpts": ["Tension headaches and migraine are common. Dehydration can trigger a headache. See a doctor if it lasts more than 3 days."]}]})
EMPTY_CALL = ToolCall(name="search_medical_knowledge", ok=True, result={"matches": []})
FAILED_CALL = ToolCall(name="search_medical_knowledge", ok=True, result={"error": "not_available"})


def reply(**kw):
    base = {"type": "medical", "symptoms": ["headache"], "condition": "Tension headache", "possible_causes": ["Tension headache", "Brain tumour"],
            "quick_tips": ["Rest in a quiet room", "Drink water"], "emergency": {"level": "see_doctor_soon", "reason": "See a doctor soon"}}
    return {**base, **kw}


def test_evidence_keeps_supported_causes_drops_unsupported_and_attaches_sources():
    out = grounding.ground(reply(), [EVIDENCE_CALL], True, "english")
    assert out["possible_causes"] == ["Tension headache"] and out["condition"] == "Tension headache"
    assert out["evidence"] == "medlineplus" and out["sources"] == [{"title": "Headache", "url": "https://medlineplus.gov/headache.html", "source": "MedlinePlus.gov"}]


@pytest.mark.parametrize("calls", [[], [EMPTY_CALL], [FAILED_CALL]])
def test_no_evidence_means_no_diagnosis_and_no_citation(calls):
    out = grounding.ground(reply(), calls, True, "english")
    assert out["possible_causes"] == [] and out["condition"] == "" and out["sources"] == [] and out["evidence"] == "none"
    assert out["symptoms"] == ["headache"] and out["emergency"]["level"] == "see_doctor_soon" and out["quick_tips"]      # the rest of the card stays useful


def test_numbers_must_come_from_the_evidence():
    out = grounding.ground(reply(quick_tips=["See a doctor if it lasts more than 3 days", "See a doctor if it lasts more than 9 days"]), [EVIDENCE_CALL], True, "english")
    assert out["quick_tips"] == ["See a doctor if it lasts more than 3 days"]


def test_links_are_removed_and_only_tool_sources_remain():
    out = grounding.ground(reply(quick_tips=["Read https://example.com/x for more", "More at [NHS](https://nhs.uk)", "www.fake.org"], emergency={"level": "not_emergency", "reason": "ok http://bad.test"}),
                           [EVIDENCE_CALL], True, "english")
    assert out["quick_tips"] == ["Read for more", "More at"] and out["emergency"]["reason"] == "ok"
    assert all("http" not in str(v) for k, v in out.items() if k != "sources")


@pytest.mark.parametrize("tip", ["Take 500 mg paracetamol", "Take 2 tablets", "Ibuprofen every 6 hours", "Take it 3 times a day", "Use 5 ml syrup"])
def test_doses_are_dropped_even_with_the_feature_off(tip):
    out = grounding.ground(reply(quick_tips=[tip, "Drink water"]), [], False, "english")
    assert out["quick_tips"] == ["Drink water"]


def test_percentages_are_dropped():
    assert grounding.ground(reply(possible_causes=["Tension 70%", "Migraine"]), [], False, "english")["possible_causes"] == ["Migraine"]


def test_feature_off_changes_nothing_else_and_adds_no_sources():
    out = grounding.ground(reply(), [], False, "english")
    assert "sources" not in out and "evidence" not in out and out["possible_causes"] == ["Tension headache", "Brain tumour"]


@pytest.mark.parametrize("language", ["urdu", "roman"])
def test_non_english_card_shows_the_source_not_unverifiable_causes(language):
    urdu = reply(possible_causes=["Tanao wala sar dard"], condition="Sar dard", quick_tips=["Aaram karein"])
    with_evidence = grounding.ground(urdu, [EVIDENCE_CALL], True, language)
    assert with_evidence["possible_causes"] == [] and with_evidence["condition"] == "" and with_evidence["quick_tips"] == ["Aaram karein"]
    assert with_evidence["sources"][0]["title"] == "Headache" and with_evidence["symptoms"] == ["headache"]
    assert grounding.ground(urdu, [EMPTY_CALL], True, language)["possible_causes"] == []


def test_other_types_pass_through():
    for r in ({"type": "message", "message": "hi"}, {"type": "emergency", "message": "x", "emergency": {"level": "emergency", "reason": ""}}):
        assert grounding.ground(r, [], True, "english") == r


# ---- margin rule of the service
chromadb = pytest.importorskip("chromadb")


def test_margin_rejects_an_unclear_best_topic(tmp_path):
    from app import medical_knowledge as mk
    from app.rag import medlineplus as mp, medlineplus_ingest as ingest, medlineplus_store as store
    from rag_test_embedder import StandInEmbedder
    from test_medlineplus import topic_xml, xml_file
    path = xml_file(tmp_path, topic_xml("1", "Alpha Topic", "<p>Alpha text for tests.</p>"), topic_xml("2", "Alpha Topic Two", "<p>Alpha text for tests two.</p>"))
    embedder = StandInEmbedder()
    client = chromadb.PersistentClient(path=str(tmp_path / "c"), settings=chromadb.config.Settings(anonymized_telemetry=False))
    chunks, _ = ingest.build_all(mp.parse_xml(path), path.name)
    collection, _ = store.open_collection(client, embedder.name)
    store.sync(collection, chunks, embedder)
    assert mk.MedicalKnowledge(collection, embedder, min_similarity=0.0, min_margin=0.0).search(["Alpha Topic"])["matches"]
    assert mk.MedicalKnowledge(collection, embedder, min_similarity=0.0, min_margin=0.4).search(["Alpha Topic"])["matches"] == []
