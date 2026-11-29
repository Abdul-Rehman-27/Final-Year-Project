"""Tests with the GENUINE intfloat/multilingual-e5-small model and a real ChromaDB index. English, Urdu and Roman Urdu.

These are SKIPPED automatically when the model is not available locally (no sentence-transformers, or not downloaded), so
a skip means "semantic retrieval was NOT verified here", never "passed". To run them:

    pip install -r requirements.txt
    python -m app.rag.index            # downloads the model once (about 470 MB) and builds the index
    pytest tests/test_rag_real_model.py -v -rs

Some queries are deliberately NOT knowledge-base aliases (paraphrases), because matching those is what embeddings are for.
Each query is its own test, so a failure names the exact query. A failing paraphrase is information about retrieval quality
(improve the knowledge-base aliases, or the query wording), not necessarily a bug in the code.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag import retrieve, vector_store
from app.rag.embedder import MODEL_ID, E5Embedder


def _load_real_model():
    try:
        embedder = E5Embedder(allow_download=False)  # never downloads during tests; run `python -m app.rag.index` first
        embedder._load()
        return embedder
    except Exception as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"


REAL = _load_real_model()
pytestmark = pytest.mark.skipif(isinstance(REAL, str), reason=f"genuine {MODEL_ID} not available locally -> semantic retrieval NOT verified ({REAL})")

ENGLISH = [
    ("chest pain", "Cardiology"),
    ("my chest feels tight and my left arm hurts", "Cardiology"),
    ("I have an itchy red rash on my skin", "Dermatology"),
    ("my little boy has a high temperature", "Pediatrics"),
    ("burning sensation when I pass urine", "Urology"),
    ("I feel sad and anxious all the time", "Psychiatry"),
]
URDU = [
    ("سینے میں درد", "Cardiology"),
    ("جلد پر خارش اور دانے", "Dermatology"),
    ("میرے بچے کو تیز بخار ہے", "Pediatrics"),
    ("پیشاب میں جلن ہوتی ہے", "Urology"),
    ("مجھے ہر وقت اداسی اور گھبراہٹ رہتی ہے", "Psychiatry"),
]
ROMAN_URDU = [
    ("seene mein dard", "Cardiology"),
    ("jild par kharish aur daane", "Dermatology"),
    ("mere bachay ko tez bukhar hai", "Pediatrics"),
    ("peshab mein jalan hoti hai", "Urology"),
    ("mujhe udaasi aur ghabrahat rehti hai", "Psychiatry"),
]
NON_MEDICAL = ["what are the hospital visiting hours", "the weather is nice today", "آج موسم بہت اچھا ہے", "aaj mausam bohat acha hai", "parking kahan hai"]


@pytest.fixture(scope="module")
def real_index(tmp_path_factory):
    import os

    path = tmp_path_factory.mktemp("real_chroma")
    old = os.environ.get("RAG_CHROMA_PATH"), os.environ.get("RAG_REQUIRE_VECTOR")
    os.environ["RAG_CHROMA_PATH"], os.environ["RAG_REQUIRE_VECTOR"] = str(path), "1"  # strict: any failure raises, no fallback
    retrieve.configure_for_testing(REAL)
    retrieve.retrieve("warm up")
    yield retrieve._state["collection"]
    retrieve.reset_state()
    for key, value in zip(("RAG_CHROMA_PATH", "RAG_REQUIRE_VECTOR"), old):
        os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)


def test_real_index_is_built_with_the_official_model(real_index):
    meta = real_index.metadata
    assert meta["model"] == MODEL_ID
    assert real_index.count() == len(vector_store.build_passages(retrieve.load_kb()))
    assert len(real_index.get(limit=1, include=["embeddings"])["embeddings"][0]) == 384  # e5-small dimension


@pytest.mark.parametrize("query,specialty", ENGLISH + URDU + ROMAN_URDU, ids=lambda v: v if isinstance(v, str) else None)
def test_query_reaches_the_right_specialty_by_vector_retrieval(real_index, query, specialty):
    hits = retrieve.retrieve(query, 3)
    assert hits[0]["method"] == "vector"
    assert hits[0]["entry"]["specialty"] == specialty, [(h["entry"]["condition"], h["raw_score"]) for h in hits]


def test_same_meaning_in_three_languages_lands_on_the_same_condition(real_index):
    tops = {retrieve.retrieve(q, 1)[0]["entry"]["condition"] for q in ("chest pain", "سینے میں درد", "seene mein dard")}
    assert tops == {"Coronary artery disease / angina"}


def test_medical_text_separates_from_non_medical_text(real_index):
    in_domain = min(retrieve.retrieve(q, 1)[0]["raw_score"] for q, _ in ENGLISH + URDU + ROMAN_URDU)
    out_of_domain = max(retrieve.retrieve(q, 1)[0]["raw_score"] for q in NON_MEDICAL)
    assert in_domain > out_of_domain, f"no clean gap: lowest medical {in_domain}, highest non-medical {out_of_domain}. Run python -m app.rag.probe"
