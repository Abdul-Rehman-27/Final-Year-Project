"""Retrieval over the MedlinePlus index with the GENUINE multilingual-e5-small. Skipped unless all three are true:
  1. sentence-transformers is installed and the model is in the local cache (or E5_MODEL_PATH is set),
  2. the index exists:  python -m app.rag.medlineplus_ingest
  3. that index was built with this model.
NOT VERIFIED YET: this could not run where it was written (no model download). The expected titles below are the user's five target
queries mapped to the MedlinePlus topics that exist in the 2026-12-01 file (there is no topic titled "Hypertension": it is "High Blood Pressure").
If one fails, read the printed ranking before changing anything; do not tune the test to pass.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag import medlineplus_ingest as ingest
from app.rag import medlineplus_store as store

EXPECTED = {"diabetes": "Diabetes", "asthma": "Asthma", "headache": "Headache", "fever": "Fever", "hypertension": "High Blood Pressure"}


@pytest.fixture(scope="module")
def live():
    pytest.importorskip("sentence_transformers")
    chromadb = pytest.importorskip("chromadb")
    from app.rag import vector_store
    from app.rag.embedder import E5Embedder

    embedder = E5Embedder()
    try:
        embedder.ensure_loaded()
    except Exception as error:
        pytest.skip(f"multilingual-e5-small not available locally: {type(error).__name__}")
    path = vector_store.chroma_path()
    if not Path(path).exists():
        pytest.skip("no ChromaDB folder: run python -m app.rag.medlineplus_ingest")
    try:
        collection = vector_store.open_client(path).get_collection(store.COLLECTION, embedding_function=None)
    except Exception:
        pytest.skip("collection medlineplus_topics not built: run python -m app.rag.medlineplus_ingest")
    if (collection.metadata or {}).get("model") != embedder.name:
        pytest.skip("index was built with a different embedding model")
    return embedder, collection


@pytest.mark.parametrize("query,title", EXPECTED.items())
def test_target_query_finds_its_topic_in_the_top_five(live, query, title):
    embedder, collection = live
    topics = store.search_topics(collection, embedder.embed_queries([query])[0], k=5)
    ranking = [(t["title"], round(t["similarity"], 3)) for t in topics]
    assert title in [t["title"] for t in topics], f"{query!r} -> {ranking}"
    assert all(t["chunk"]["metadata"]["language"] == "English" and t["url"].startswith("https://medlineplus.gov/") for t in topics)


def test_meaning_not_spelling(live):
    """English paraphrases (4 of 5 needed; the spelling stand-in scores 1) and Urdu / Roman Urdu routed through phase 1. Raw Roman Urdu is not judged."""
    embedder, collection = live
    passed, rows = ingest.semantic_check(collection, embedder)
    assert passed, rows
