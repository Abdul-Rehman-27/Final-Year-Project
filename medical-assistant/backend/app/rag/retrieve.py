"""Knowledge-base retrieval for the chatbot (step 2 of the two-call pipeline).

PRIMARY: semantic vector retrieval. Query -> multilingual-e5-small embedding ("query: " prefix) -> ChromaDB cosine search over
the knowledge-base passages (see vector_store.py). English, Urdu and Roman Urdu all go through the same path.

FALLBACK: the original character 3-gram TF-IDF + alias matching, kept unchanged below. It is used ONLY when the vector path
cannot run (model not installed or not downloaded, ChromaDB error). Every retrieval is logged with the method used:
    RAG retrieval method=vector ...            vector retrieval answered
    RAG retrieval method=keyword_fallback ...  fallback answered (the reason is logged as a WARNING)
Set RAG_REQUIRE_VECTOR=1 to make a vector failure raise instead of falling back (use it to prove the vector path works).

Return shape is unchanged: [{entry, score}] best first, score roughly 0..1 where recommend.CONFIDENT (0.3) means "confident".
Each hit also carries "method" ("vector" | "keyword_fallback"); for vector hits, "raw_score" is the true cosine similarity.

SCORE CALIBRATION (provisional): e5 cosine similarities are bunched high (roughly 0.7-0.9), so raw cosine cannot be compared with
recommend.CONFIDENT directly. The vector score is a linear rescale: (cosine - FLOOR) / (CEIL - FLOOR), clamped to 0..1, with
RAG_SCORE_FLOOR / RAG_SCORE_CEIL defaulting to 0.80 / 0.92. Those defaults are an UNVERIFIED starting guess made without the
model; run `python -m app.rag.probe` with the real model and set the two variables it suggests.
"""
import json
import logging
import math
import os
import re
import threading
import time
from collections import Counter
from pathlib import Path

from app.rag import embedder as embedder_module
from app.rag import vector_store

KB_PATH = Path(__file__).with_name("knowledge_base.json")
logger = logging.getLogger("app.rag")
RETRY_SECONDS = 300  # after a vector failure, go straight to the fallback for this long before trying the model again
_QUERY_CACHE_MAX = 256

_cache: dict = {}
_lock = threading.RLock()
_state: dict = {"embedder": None, "override": False, "client": None, "client_path": None, "collection": None, "failed_until": 0.0, "last_error": None, "queries": {}}


def _ensure_logging() -> None:
    """Make the method log visible under uvicorn (which leaves the root logger unconfigured) without duplicating it elsewhere."""
    logger.setLevel(logging.INFO)
    if not logging.getLogger().handlers and not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(message)s"))
        logger.addHandler(handler)


_ensure_logging()


# ----------------------------------------------------------------------------------------------------------------------
# Knowledge base
# ----------------------------------------------------------------------------------------------------------------------
def load_kb() -> dict:
    if "kb" not in _cache:
        _cache["kb"] = json.loads(KB_PATH.read_text(encoding="utf-8"))
    return _cache["kb"]


def departments() -> dict:
    return load_kb()["departments"]


# ----------------------------------------------------------------------------------------------------------------------
# Vector retrieval (primary)
# ----------------------------------------------------------------------------------------------------------------------
def _float_env(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def rescale(raw: float) -> float:
    """Cosine similarity -> the 0..1 score recommend.py expects. Provisional calibration, see the module docstring."""
    floor, ceil = _float_env("RAG_SCORE_FLOOR", 0.80), _float_env("RAG_SCORE_CEIL", 0.92)
    if ceil <= floor:
        floor, ceil = 0.80, 0.92
    return max(0.0, min(1.0, (raw - floor) / (ceil - floor)))


def get_embedder():
    """The active embedder: the real e5 model, unless a test installed a stand-in (tests only, see configure_for_testing)."""
    with _lock:
        if _state["embedder"] is None:
            _state["embedder"] = embedder_module.E5Embedder()
        embedder = _state["embedder"]
    if getattr(embedder, "TEST_ONLY", False) and "PYTEST_CURRENT_TEST" not in os.environ:
        raise RuntimeError(f"{embedder.name} is a test-only embedder and can never be used outside the test suite")
    return embedder


def _collection():
    """Open ChromaDB and make sure the index matches the knowledge base and embedder (building it on first use)."""
    with _lock:
        path = vector_store.chroma_path()
        embedder = get_embedder()
        if _state["collection"] is not None and _state["client_path"] == path:
            return embedder, _state["collection"]
        getattr(embedder, "ensure_loaded", lambda: None)()  # no model -> fail here, before any ChromaDB folder is created
        client = vector_store.open_client(path)
        collection = vector_store.ensure_index(client, load_kb(), embedder)
        _state.update(client=client, client_path=path, collection=collection)
        return embedder, collection


def _query_vector(embedder, query: str) -> list[float]:
    key = (embedder.name, query)
    cached = _state["queries"].get(key)
    if cached is None:
        cached = embedder.embed_queries([query])[0]
        if len(_state["queries"]) >= _QUERY_CACHE_MAX:
            _state["queries"].clear()
        _state["queries"][key] = cached
    return cached


def _vector_retrieve(query: str, k: int) -> list[dict]:
    embedder, collection = _collection()
    found = vector_store.search(collection, _query_vector(embedder, query), load_kb(), k)
    return [{"entry": hit["entry"], "score": round(rescale(hit["raw"]), 4), "raw_score": round(hit["raw"], 4), "method": "vector"} for hit in found]


# ----------------------------------------------------------------------------------------------------------------------
# Keyword matching (runtime fallback; this is the previous implementation, unchanged)
# ----------------------------------------------------------------------------------------------------------------------
def _grams(text: str) -> Counter:
    grams: Counter = Counter()
    for word in re.findall(r"[\w\u0600-\u06ff]+", text.lower()):
        padded = f" {word} "
        if len(padded) <= 3:
            grams[padded] += 1
        for i in range(len(padded) - 2):
            grams[padded[i:i + 3]] += 1
    return grams


def embed(text: str) -> Counter:
    return _grams(text)


def _weigh(counter: Counter, idf: dict) -> dict:
    vector = {gram: count * idf.get(gram, 1.0) for gram, count in counter.items()}
    norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
    return {gram: value / norm for gram, value in vector.items()}


def _keyword_index() -> None:
    if "vectors" not in _cache:
        kb = load_kb()
        docs = [embed(" ".join([entry["condition"], *entry["aliases"]])) for entry in kb["conditions"]]
        df: Counter = Counter()
        for doc in docs:
            df.update(doc.keys())
        n = len(docs)
        idf = {gram: math.log((1 + n) / (1 + count)) + 1 for gram, count in df.items()}
        _cache.update(idf=idf, vectors=[_weigh(doc, idf) for doc in docs])


def _keyword_retrieve(query: str, k: int) -> list[dict]:
    kb = load_kb()
    _keyword_index()
    qvec = _weigh(embed(query), _cache["idf"])
    lowered = query.lower()
    hits = []
    for entry, vector in zip(kb["conditions"], _cache["vectors"]):
        score = sum(weight * vector.get(gram, 0.0) for gram, weight in qvec.items())
        # An alias found inside the query is a strong signal, and a longer (more specific) alias counts for more.
        matched = [len(alias) for alias in entry["aliases"] if len(alias) >= 4 and alias.lower() in lowered]
        if matched:
            score += 0.3 + 0.5 * min(1.0, max(matched) / max(len(lowered), 1))
        hits.append({"entry": entry, "score": round(score, 4), "method": "keyword_fallback"})
    hits.sort(key=lambda hit: hit["score"], reverse=True)
    return hits[:k]


# ----------------------------------------------------------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------------------------------------------------------
def _log(method: str, query: str, hits: list[dict], reason: str | None = None) -> None:
    top = hits[0] if hits else None
    detail = f"top={top['entry']['condition']!r} score={top['score']}" if top else "top=none"
    if top and "raw_score" in top:
        detail += f" cosine={top['raw_score']}"
    if method == "vector":
        logger.info("RAG retrieval method=vector model=%s query_chars=%d %s", get_embedder().name, len(query), detail)
    else:
        logger.info("RAG retrieval method=keyword_fallback reason=%s query_chars=%d %s", reason, len(query), detail)


def retrieve(query: str, k: int = 4) -> list[dict]:
    """Top-k knowledge-base entries for the query, best first: [{entry, score, method}]. Vector first, keyword matching as fallback."""
    query = (query or "").strip()
    if not query:
        return []
    require_vector = os.environ.get("RAG_REQUIRE_VECTOR", "0") == "1"
    reason = None
    if time.monotonic() < _state["failed_until"] and not require_vector:
        reason = f"vector backend cooling down after error: {_state['last_error']}"
    else:
        try:
            hits = _vector_retrieve(query, k)
            _state["failed_until"], _state["last_error"] = 0.0, None
            _log("vector", query, hits)
            return hits
        except Exception as error:  # model missing / not downloaded / ChromaDB problem: never break the chat
            if require_vector:
                raise
            reason = f"{type(error).__name__}: {error}"
            with _lock:
                _state.update(failed_until=time.monotonic() + RETRY_SECONDS, last_error=reason, collection=None)
            logger.warning("RAG vector retrieval unavailable, using keyword fallback for the next %ds. %s", RETRY_SECONDS, reason)
    hits = _keyword_retrieve(query, k)
    _log("keyword_fallback", query, hits, reason)
    return hits


def status() -> dict:
    """Current state of the vector backend, for diagnostics and tests."""
    return {"embedder": getattr(_state["embedder"], "name", None), "index_open": _state["collection"] is not None, "cooling_down": time.monotonic() < _state["failed_until"], "last_error": _state["last_error"], "chroma_path": str(vector_store.chroma_path())}


# ----------------------------------------------------------------------------------------------------------------------
# Test hooks. The stand-in embedder lives in tests/, outside this package, and get_embedder() refuses it outside pytest.
# ----------------------------------------------------------------------------------------------------------------------
def configure_for_testing(embedder) -> None:
    if getattr(embedder, "TEST_ONLY", False) and "PYTEST_CURRENT_TEST" not in os.environ:
        raise RuntimeError("Test-only embedders can only be installed while pytest is running")
    with _lock:
        reset_state()
        _state.update(embedder=embedder, override=True)


def reset_state() -> None:
    with _lock:
        _state.update(embedder=None, override=False, client=None, client_path=None, collection=None, failed_until=0.0, last_error=None, queries={})
