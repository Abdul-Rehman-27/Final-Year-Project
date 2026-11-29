"""Tests for the vector-retrieval PLUMBING: ChromaDB indexing/storage/search, prefixes, fallback, logging, isolation.

These use the TEST-ONLY stand-in embedder (tests/rag_test_embedder.py), which is spelling-based, not semantic. They prove the
Chroma pipeline is really used; they do NOT prove multilingual semantic quality. That is tests/test_rag_real_model.py.
"""
import asyncio
import copy
import logging
import math
import re
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import recommend
from app.rag import embedder as embedder_module
from app.rag import retrieve, vector_store
from rag_test_embedder import BrokenEmbedder, StandInEmbedder

APP_RAG = Path(__file__).resolve().parents[1] / "app" / "rag"


@pytest.fixture
def rag(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.delenv("RAG_REQUIRE_VECTOR", raising=False)
    embedder = StandInEmbedder()
    retrieve.configure_for_testing(embedder)
    yield embedder
    retrieve.reset_state()


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


# ---------------------------------------------------------------- the Chroma index really holds the knowledge base


def test_index_contains_exactly_the_knowledge_base_passages(rag):
    retrieve.retrieve("chest pain")
    collection = retrieve._state["collection"]
    kb = retrieve.load_kb()
    expected = vector_store.build_passages(kb)
    stored = collection.get(include=["metadatas", "documents"])
    assert collection.count() == len(expected) > len(kb["conditions"])
    assert set(stored["ids"]) == {p["id"] for p in expected}
    assert all(re.fullmatch(r"c\d+:(name|summary|a\d+)", i) for i in stored["ids"])
    assert {frozenset(m) for m in stored["metadatas"]} == {frozenset({"cond", "condition", "specialty", "kind"})}
    assert {m["kind"] for m in stored["metadatas"]} == {"condition", "summary", "alias"}


def test_doctors_and_slots_are_never_embedded():
    for source in APP_RAG.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert "hospital_connector" not in text, source.name
        assert "portal_flow" not in text, source.name
    passages = vector_store.build_passages(retrieve.load_kb())
    assert all(p["meta"]["kind"] in {"condition", "summary", "alias"} for p in passages)


def test_stored_vectors_are_the_embedders_passage_vectors(rag):
    retrieve.retrieve("chest pain")
    collection = retrieve._state["collection"]
    stored = collection.get(ids=["c0:name"], include=["documents", "embeddings"])
    assert cosine(list(stored["embeddings"][0]), rag.embed_passages([stored["documents"][0]])[0]) > 0.9999


# ---------------------------------------------------------------- retrieval goes through Chroma, not text matching


def test_retrieve_uses_vector_path_and_scores_come_from_chroma(rag):
    hits = retrieve.retrieve("chest pain", 4)
    assert hits and all(h["method"] == "vector" for h in hits)
    assert hits[0]["entry"]["specialty"] == "Cardiology"
    assert set(hits[0]) == {"entry", "score", "raw_score", "method"}  # entry/score shape preserved, plus diagnostics
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)

    # The reported cosine must equal the cosine between the query vector and the vector stored in ChromaDB for the matched passage.
    collection = retrieve._state["collection"]
    query_vector = rag.embed_queries(["chest pain"])[0]
    stored = collection.get(include=["embeddings", "metadatas"])
    best = max(cosine(query_vector, list(v)) for v, m in zip(stored["embeddings"], stored["metadatas"]) if m["condition"] == hits[0]["entry"]["condition"])
    assert hits[0]["raw_score"] == pytest.approx(best, abs=1e-3)


def test_queries_use_the_query_side_and_passages_the_passage_side(rag):
    retrieve.retrieve("skin rash")
    assert rag.query_calls == [["skin rash"]]
    assert rag.passage_calls  # the knowledge base was embedded on the passage side
    retrieve.retrieve("skin rash")  # identical query: served from the small query-vector cache
    assert len(rag.query_calls) == 1


def test_index_is_persistent_and_not_rebuilt(rag, tmp_path):
    retrieve.retrieve("chest pain")
    built = len(rag.passage_calls)
    retrieve.reset_state()
    retrieve.configure_for_testing(rag)  # a fresh process would start like this, with the same on-disk index
    retrieve.retrieve("chest pain")
    assert len(rag.passage_calls) == built  # nothing re-embedded: the index was loaded from disk


def test_stale_index_is_rebuilt_when_kb_or_model_changes(tmp_path):
    kb = copy.deepcopy(retrieve.load_kb())
    client = vector_store.open_client(tmp_path / "c")
    emb = StandInEmbedder()
    vector_store.ensure_index(client, kb, emb)
    first = len(emb.passage_calls)
    vector_store.ensure_index(client, kb, emb)
    assert len(emb.passage_calls) == first  # up to date: untouched

    kb["conditions"][0]["aliases"].append("brand new alias")
    collection = vector_store.ensure_index(client, kb, emb)
    assert len(emb.passage_calls) > first and collection.count() == len(vector_store.build_passages(kb))

    before = len(emb.passage_calls)
    emb.name = "TEST-ONLY-OTHER-MODEL"
    vector_store.ensure_index(client, kb, emb)
    assert len(emb.passage_calls) > before  # a different model's vectors are never mixed with the old ones


def test_empty_query_returns_nothing(rag):
    assert retrieve.retrieve("   ") == [] and retrieve.retrieve("") == []


# ---------------------------------------------------------------- logging: vector vs fallback is always visible


def test_vector_retrieval_is_logged(rag, caplog):
    with caplog.at_level(logging.INFO, logger="app.rag"):
        retrieve.retrieve("chest pain")
    assert any("method=vector" in r.getMessage() and "TEST-ONLY" in r.getMessage() for r in caplog.records)
    assert not any("keyword_fallback" in r.getMessage() for r in caplog.records)


def test_log_does_not_contain_the_patients_text(rag, caplog):
    with caplog.at_level(logging.INFO, logger="app.rag"):
        retrieve.retrieve("my secret symptom description")
    assert "secret" not in " ".join(r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- runtime fallback


def test_model_failure_falls_back_to_keyword_matching_and_says_so(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("RAG_CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.delenv("RAG_REQUIRE_VECTOR", raising=False)
    broken = BrokenEmbedder()
    retrieve.configure_for_testing(broken)
    try:
        with caplog.at_level(logging.INFO, logger="app.rag"):
            hits = retrieve.retrieve("chest pain")
        assert hits[0]["method"] == "keyword_fallback" and hits[0]["entry"]["specialty"] == "Cardiology"
        assert any(r.levelno == logging.WARNING and "keyword fallback" in r.getMessage() and "simulated" in r.getMessage() for r in caplog.records)
        assert any("method=keyword_fallback" in r.getMessage() for r in caplog.records)
        assert retrieve.status()["cooling_down"] is True
        calls = len(broken.query_calls)
        assert retrieve.retrieve("skin rash")[0]["method"] == "keyword_fallback"
        assert len(broken.query_calls) == calls  # cooldown: the broken model is not retried on every request
    finally:
        retrieve.reset_state()


def test_chromadb_failure_falls_back(rag, monkeypatch, caplog):
    def boom(_path):
        raise RuntimeError("simulated chroma failure")

    monkeypatch.setattr(vector_store, "open_client", boom)
    with caplog.at_level(logging.INFO, logger="app.rag"):
        hits = retrieve.retrieve("chest pain")
    assert hits[0]["method"] == "keyword_fallback" and hits[0]["entry"]["specialty"] == "Cardiology"
    assert any("simulated chroma failure" in r.getMessage() for r in caplog.records)


def test_fallback_recovers_after_cooldown(rag, monkeypatch):
    real_open = vector_store.open_client
    state = {"down": True}

    def flaky(path):
        if state["down"]:
            raise RuntimeError("down")
        return real_open(path)

    monkeypatch.setattr(vector_store, "open_client", flaky)
    assert retrieve.retrieve("chest pain")[0]["method"] == "keyword_fallback"
    state["down"] = False
    retrieve._state["failed_until"] = 0.0  # cooldown elapsed
    assert retrieve.retrieve("chest pain")[0]["method"] == "vector"


def test_require_vector_mode_raises_instead_of_falling_back(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setenv("RAG_REQUIRE_VECTOR", "1")
    retrieve.configure_for_testing(BrokenEmbedder())
    try:
        with pytest.raises(OSError):
            retrieve.retrieve("chest pain")
    finally:
        retrieve.reset_state()


def test_default_state_without_the_model_installed_still_answers(tmp_path, monkeypatch):
    """No stand-in installed: the production embedder is used, and with no model available we must still get answers (fallback)."""
    monkeypatch.setenv("RAG_CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.delenv("RAG_REQUIRE_VECTOR", raising=False)
    retrieve.reset_state()
    hits = retrieve.retrieve("chest pain")
    assert hits[0]["entry"]["specialty"] == "Cardiology"
    assert hits[0]["method"] in {"vector", "keyword_fallback"}  # which one depends on whether the real model is installed here
    retrieve.reset_state()


# ---------------------------------------------------------------- the stand-in can never be a production embedder


def test_standin_is_refused_outside_pytest(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    with pytest.raises(RuntimeError, match="(?i)test-only"):
        retrieve.configure_for_testing(StandInEmbedder())
    retrieve._state["embedder"] = StandInEmbedder()  # even if forced into place, using it is refused
    try:
        with pytest.raises(RuntimeError, match="(?i)test-only"):
            retrieve.get_embedder()
    finally:
        retrieve.reset_state()


def test_production_never_imports_the_standin_and_defaults_to_e5():
    for source in APP_RAG.glob("*.py"):
        assert "rag_test_embedder" not in source.read_text(encoding="utf-8"), source.name
    retrieve.reset_state()
    active = retrieve.get_embedder()
    assert isinstance(active, embedder_module.E5Embedder) and active.TEST_ONLY is False
    assert active.name == "intfloat/multilingual-e5-small"
    retrieve.reset_state()


# ---------------------------------------------------------------- the real embedder's contract (model stubbed, no download)


def test_e5_embedder_uses_official_model_id_prefixes_and_local_only_by_default(monkeypatch):
    seen = {}

    class FakeModel:
        def __init__(self, name, device=None, local_files_only=None):
            seen.update(name=name, device=device, local_only=local_files_only)

        def encode(self, texts, normalize_embeddings=None, **_kw):
            seen.setdefault("batches", []).append(list(texts))
            seen["normalize"] = normalize_embeddings
            return [[0.0] * 384 for _ in texts]

    fake_module = types.ModuleType("sentence_transformers")
    fake_module.SentenceTransformer = FakeModel
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_module)
    monkeypatch.delenv("E5_MODEL_PATH", raising=False)
    monkeypatch.delenv("E5_ALLOW_DOWNLOAD", raising=False)

    e = embedder_module.E5Embedder()
    e.embed_queries(["seene mein dard"])
    e.embed_passages(["Hypertension"])
    assert seen["name"] == "intfloat/multilingual-e5-small"
    assert seen["local_only"] is True and seen["normalize"] is True
    assert seen["batches"] == [["query: seene mein dard"], ["passage: Hypertension"]]

    seen.clear()
    embedder_module.E5Embedder(allow_download=True, model_path="/models/e5")._load()
    assert seen["name"] == "/models/e5" and seen["local_only"] is False


# ---------------------------------------------------------------- recommend.py is unchanged and works on the vector path


def test_recommend_pipeline_runs_on_the_vector_path(rag):
    async def model_says_hypertension(messages, **_kw):
        return {"text": '{"condition": "Hypertension", "specialty": "Cardiology"}'}

    result = asyncio.run(recommend.recommend_specialty("my blood pressure is high", model_says_hypertension, {}))
    assert result["source"] == "rag" and result["specialty"] == "Cardiology"
    assert any(call for call in rag.query_calls)  # the condition name went through the embedder and ChromaDB


def test_non_medical_text_scores_below_the_confidence_threshold(rag, monkeypatch):
    # The stand-in's cosines live in a different range than e5's, so its calibration is set explicitly here (plumbing test only).
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.30")
    monkeypatch.setenv("RAG_SCORE_CEIL", "0.50")
    assert not recommend.has_symptom_content("zzzz qqqq xxxx")
    assert recommend.has_symptom_content("chest pain")


def test_score_rescale_is_configurable_and_clamped(monkeypatch):
    monkeypatch.delenv("RAG_SCORE_FLOOR", raising=False)
    monkeypatch.delenv("RAG_SCORE_CEIL", raising=False)
    assert retrieve.rescale(0.80) == 0.0 and retrieve.rescale(0.92) == 1.0
    assert retrieve.rescale(0.836) == pytest.approx(0.3, abs=1e-6)  # with the default guess, 0.3 ("confident") sits at cosine 0.836
    assert retrieve.rescale(0.2) == 0.0 and retrieve.rescale(1.0) == 1.0
    monkeypatch.setenv("RAG_SCORE_FLOOR", "0.70")
    monkeypatch.setenv("RAG_SCORE_CEIL", "0.90")
    assert retrieve.rescale(0.80) == pytest.approx(0.5)
    monkeypatch.setenv("RAG_SCORE_CEIL", "0.60")  # nonsense (ceil <= floor) falls back to the defaults instead of dividing by zero
    assert retrieve.rescale(0.86) == pytest.approx(0.5)
