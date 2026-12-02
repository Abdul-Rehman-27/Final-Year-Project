"""Phase 4: the `search_medical_knowledge` tool. Fixture topics are synthetic (no medical text is invented). The embedder is the TEST-ONLY
spelling-based stand-in, so these tests prove the RULES (what may be embedded, the floor, the evidence, the isolation), not semantic quality."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MEDICAL_ASSISTANT_DB", str(Path(tempfile.mkdtemp()) / "test.sqlite3"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

chromadb = pytest.importorskip("chromadb")

from app import agent as agent_loop, medical_knowledge as mk, medical_safety, tools as agent_tools
from app.core import settings
from app.rag import medlineplus as mp, medlineplus_ingest as ingest, medlineplus_store as store
from rag_test_embedder import BrokenEmbedder, StandInEmbedder
from test_medlineplus import topic_xml, xml_file

HEADACHE = ("<h3>What is Headache?</h3>\n<p>Headache is a placeholder sentence about pain in the head for tests.</p>\n"
            "<h3>Treatment of Headache</h3>\n<p>Rest in a quiet room is placeholder advice for tests.</p>")
FEVER = "<p>Fever is a placeholder sentence about a high body temperature for tests.</p>"
OTHER = "<p>Zebra is placeholder text about something unrelated.</p>"


@pytest.fixture
def service(tmp_path):
    path = xml_file(tmp_path, topic_xml("1", "Headache", HEADACHE, also=["Head pain"]), topic_xml("2", "Fever", FEVER, also=["High temperature"]),
                    topic_xml("3", "Zebra Topic", OTHER))
    embedder = StandInEmbedder()
    client = chromadb.PersistentClient(path=str(tmp_path / "chroma"), settings=chromadb.config.Settings(anonymized_telemetry=False))
    chunks, _ = ingest.build_all(mp.parse_xml(path), path.name)
    collection, _ = store.open_collection(client, embedder.name)
    store.sync(collection, chunks, embedder)
    return mk.MedicalKnowledge(collection, embedder, min_similarity=0.5, max_topics=2, chunks_per_topic=2, max_chars=3000), embedder


# ---------------------------------------------------------------- what may be embedded
def state_with(symptoms):
    return {medical_safety.CONTEXT_KEY: {"symptoms": symptoms, "duration": None, "pending": None}}


def test_english_patient_may_use_a_plain_english_model_query():
    assert mk.choose_queries("english", "headache", {}) == ["headache"]


@pytest.mark.parametrize("language", ["roman", "urdu"])
def test_non_english_patient_text_is_never_embedded_raw(language):
    state = state_with(["headache", "fever"])
    assert mk.choose_queries(language, "sar mein dard", state) == ["headache", "fever"]      # the model's own query is ignored
    assert mk.choose_queries(language, "سر میں درد", state) == ["headache", "fever"]


def test_free_text_answers_are_not_canonical_and_are_dropped():
    assert mk.choose_queries("roman", "x", state_with(["mere pet mein ajeeb sa dard", "fever"])) == ["fever"]
    assert mk.choose_queries("roman", "x", state_with(["mere pet mein ajeeb sa dard"])) == []     # nothing safe to embed: no route


def test_english_with_non_latin_query_falls_back_to_canonical_symptoms():
    assert mk.choose_queries("english", "سر میں درد", state_with(["headache"])) == ["headache"]


def test_embedder_is_never_called_when_nothing_is_safe_to_embed(service):
    svc, embedder = service
    assert svc.search([]) == mk.NO_MATCH and embedder.query_calls == []


# ---------------------------------------------------------------- retrieval rules
def test_best_topic_is_found_and_evidence_is_its_own_content_with_the_source(service):
    svc, _ = service
    result = svc.search(["Head pain"])                 # an alias hit identifies the topic ...
    match = result["matches"][0]
    assert (match["title"], match["url"], match["source"], match["source_id"]) == ("Headache", "https://medlineplus.gov/t1.html", "MedlinePlus.gov", "S1")
    assert all("placeholder" in e and not e.startswith("Head pain.") for e in match["excerpts"])   # ... but the evidence is content chunks, not the alias chunk
    assert "Zebra" not in json.dumps(result)


def test_floor_gives_no_match_and_no_invented_source(service):
    svc, _ = service
    svc.min_similarity = 0.999
    result = svc.search(["completely unrelated words qqq"])
    assert result["matches"] == [] and "name no source" in result["next"]


def test_one_search_per_symptom_and_distinct_topics(service):
    svc, embedder = service
    result = svc.search(["Head pain", "High temperature", "Head pain"])
    assert [m["title"] for m in result["matches"]] == ["Headache", "Fever"] and len(embedder.query_calls) == 1   # one batch for the queries


def test_evidence_size_is_capped_but_never_empty(service):
    svc, _ = service
    svc.max_chars = 10
    assert len(svc.search(["Head pain"])["matches"][0]["excerpts"]) == 1


# ---------------------------------------------------------------- the tool
class Ctx(agent_loop.AgentContext):
    pass


def make_tool(svc):
    spec = next(t for t in agent_tools.build_tools(connector=None, portal_on=False, knowledge=svc) if t.name == "search_medical_knowledge")
    return spec


def test_tool_is_offered_only_when_a_service_exists(service):
    svc, _ = service
    assert "search_medical_knowledge" in {t.name for t in agent_tools.build_tools(connector=None, portal_on=False, knowledge=svc)}
    assert "search_medical_knowledge" not in {t.name for t in agent_tools.build_tools(connector=None, portal_on=False)}


@pytest.mark.asyncio
async def test_tool_routes_roman_urdu_through_canonical_symptoms(service):
    svc, embedder = service
    context = agent_loop.AgentContext(patient_id="1", conversation_id="c", language="roman", state=state_with(["headache"]))
    result = await make_tool(svc).run(context, query="sar mein dard hai bahut")
    assert embedder.query_calls == [["headache"]] and result["matches"][0]["title"] == "Headache"


@pytest.mark.asyncio
async def test_tool_reports_not_available_when_the_index_fails(service):
    svc, _ = service
    svc.embedder = BrokenEmbedder()
    context = agent_loop.AgentContext(patient_id="1", conversation_id="c", language="english", state={})
    assert await make_tool(svc).run(context, query="headache") == {"error": "not_available"}


def test_sources_come_from_tool_results_only(service):
    svc, _ = service
    call = agent_loop.ToolCall(name="search_medical_knowledge", ok=True, result=svc.search(["Head pain"]))
    assert mk.knowledge_sources([call]) == [{"title": "Headache", "url": "https://medlineplus.gov/t1.html", "source": "MedlinePlus.gov"}]


def test_review_note_when_a_medical_answer_skips_the_tool():
    medical = {"type": "medical", "emergency": {"level": "see_doctor_soon"}}
    assert agent_tools.tool_review_note("sore throat for two days", medical, [], {"search_medical_knowledge", "find_doctors"}) == agent_tools.KNOWLEDGE_NOTE
    assert agent_tools.tool_review_note("x", medical, [], {"find_doctors"}) is None                      # tool not offered: no note
    emergency = {"type": "medical", "emergency": {"level": "emergency"}}
    assert agent_tools.tool_review_note("x", emergency, [], {"search_medical_knowledge"}) is None


def test_defaults_keep_the_feature_off():
    assert settings.MEDICAL_KB_ENABLED is False and mk.get_knowledge_service() is None


# ---------------------------------------------------------------- end to end through the real API with a scripted model
def test_end_to_end_roman_urdu_turn_reaches_the_index_with_english_only(monkeypatch, service, tmp_path):
    from fastapi.testclient import TestClient
    from app import api
    from app.main import app
    svc, embedder = service
    monkeypatch.setattr(mk, "get_knowledge_service", lambda: svc)
    monkeypatch.setattr(settings, "AGENT_ENABLED", True)
    reply = {"type": "medical", "symptoms": ["headache"], "condition": "Headache", "possible_causes": ["Tension"], "quick_tips": ["rest"],
             "emergency": {"level": "see_doctor_soon", "reason": "see a doctor"}}
    outputs = [json.dumps({"action": "tool", "tool": "search_medical_knowledge", "args": {"query": "sar mein dard"}}), json.dumps({"action": "final", "reply": reply})]
    seen = []

    async def scripted(messages, **kwargs):
        seen.append(messages)
        return {"text": outputs.pop(0), "usage": {"total_tokens": 1}, "provider": "fake", "model": "fake"}
    monkeypatch.setattr(api, "chat", scripted)
    with TestClient(app) as client:
        cid = client.post("/api/v1/chat/sessions", json={"patient_id": "7"}).json()["id"]
        out = client.post(f"/api/v1/chat/sessions/{cid}/messages", json={"patient_id": "7", "message": "mujhe 2 din se sar mein dard hai"}).json()
    assert out["structured"]["type"] == "medical"
    assert embedder.query_calls == [["headache"]]                       # the Roman Urdu text was never embedded
    assert "Headache is a placeholder sentence" in json.dumps(seen[1])   # the model saw the MedlinePlus excerpt in the second call


# ---------------------------------------------------------------- symptom -> topic mapping (real calibration result)
def test_every_mapped_symptom_is_canonical_and_every_canonical_symptom_is_decided():
    from app.query_understanding import CANONICAL_SYMPTOMS
    assert set(mk.SYMPTOM_TOPICS) <= CANONICAL_SYMPTOMS and CANONICAL_SYMPTOMS - set(mk.SYMPTOM_TOPICS) == {"loss of appetite"}


def test_mapped_titles_exist_in_the_real_medlineplus_file():
    path = mp.default_xml_path()
    if not Path(path).exists():
        pytest.skip("MedlinePlus XML not present")
    titles = {t.title for t in mp.parse_xml(path).topics}
    assert [t for t in mk.SYMPTOM_TOPICS.values() if t not in titles] == []


def test_a_canonical_symptom_uses_the_mapping_not_cosine(service, monkeypatch):
    svc, _ = service
    monkeypatch.setitem(mk.SYMPTOM_TOPICS, "headache", "Fever")          # the mapping decides, whatever the vectors say
    assert svc.search(["headache"])["matches"][0]["title"] == "Fever"


def test_an_unmapped_canonical_symptom_gets_no_evidence(service):
    svc, _ = service
    assert svc.search(["loss of appetite"])["matches"] == []
