"""ChromaDB index of the clinical knowledge base (knowledge_base.json) and semantic search over it.

Only knowledge-base text is embedded. Doctors and appointment slots are NEVER indexed: they come from the live hospital
database, exactly as before.

What is stored per condition (all as "passage" texts, vectors computed by the embedder we are given):
  - one passage per alias       "<alias> (<condition>)"   short, so one symptom phrase can match precisely
  - one passage for the name    "<condition>"
  - one summary passage         "<condition>. alias1, alias2, ..."   so multi-symptom queries can match
The condition's score for a query is its best passage (max cosine similarity). Aliases are in English, Urdu and Roman Urdu
and each one is tied to the English condition name, which is what lets a Roman Urdu query land on the right English entry.

Embeddings are supplied by us (embedding_function=None), so Chroma never downloads or runs a model of its own.
"""
import hashlib
import json
import os
from pathlib import Path

COLLECTION = "kb_conditions"
FORMAT_VERSION = 1  # bump when the passage layout changes, so old indexes are rebuilt
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "chroma"
PASSAGES_PER_QUERY = 30


def chroma_path() -> Path:
    return Path(os.environ.get("RAG_CHROMA_PATH") or DEFAULT_PATH)


def kb_fingerprint(kb: dict) -> str:
    payload = json.dumps([[c["condition"], c["specialty"], c["aliases"]] for c in kb["conditions"]], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_passages(kb: dict) -> list[dict]:
    """[{id, text, meta}] for every knowledge-base condition. Nothing else is ever added to the index."""
    passages = []
    for index, entry in enumerate(kb["conditions"]):
        condition = entry["condition"]
        base = {"cond": index, "condition": condition, "specialty": entry["specialty"]}
        passages.append({"id": f"c{index}:name", "text": condition, "meta": {**base, "kind": "condition"}})
        passages.append({"id": f"c{index}:summary", "text": f"{condition}. {', '.join(entry['aliases'])}", "meta": {**base, "kind": "summary"}})
        for number, alias in enumerate(entry["aliases"]):
            passages.append({"id": f"c{index}:a{number}", "text": f"{alias} ({condition})", "meta": {**base, "kind": "alias"}})
    return passages


def open_client(path: Path):
    import chromadb
    from chromadb.config import Settings

    Path(path).mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))


def _get_collection(client):
    return client.get_collection(COLLECTION, embedding_function=None)


def index_matches(client, kb: dict, model_name: str) -> bool:
    try:
        meta = _get_collection(client).metadata or {}
    except Exception:
        return False
    return meta.get("kb_sha") == kb_fingerprint(kb) and meta.get("model") == model_name and meta.get("format") == FORMAT_VERSION


def ensure_index(client, kb: dict, embedder, force: bool = False):
    """The collection for this knowledge base and embedder. Built when missing, stale (KB or model changed) or forced."""
    if not force and index_matches(client, kb, embedder.name):
        return _get_collection(client)
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass  # nothing to delete on a first run
    passages = build_passages(kb)
    collection = client.create_collection(
        COLLECTION,
        embedding_function=None,
        metadata={"hnsw:space": "cosine", "kb_sha": kb_fingerprint(kb), "model": embedder.name, "format": FORMAT_VERSION, "passages": len(passages)},
    )
    batch = 64
    for start in range(0, len(passages), batch):
        chunk = passages[start:start + batch]
        collection.add(
            ids=[p["id"] for p in chunk],
            documents=[p["text"] for p in chunk],
            embeddings=embedder.embed_passages([p["text"] for p in chunk]),
            metadatas=[p["meta"] for p in chunk],
        )
    return collection


def search(collection, query_vector: list[float], kb: dict, k: int) -> list[dict]:
    """Top-k conditions by best-passage cosine similarity: [{entry, raw, matched}], best first. `raw` is the cosine in [-1, 1]."""
    count = collection.count()
    if count == 0:
        return []
    result = collection.query(query_embeddings=[query_vector], n_results=min(PASSAGES_PER_QUERY, count), include=["metadatas", "distances", "documents"])
    best: dict[int, dict] = {}
    for meta, distance, document in zip(result["metadatas"][0], result["distances"][0], result["documents"][0]):
        similarity = 1.0 - float(distance)  # Chroma's cosine distance is 1 - cosine similarity
        cond = int(meta["cond"])
        if cond not in best or similarity > best[cond]["raw"]:
            best[cond] = {"entry": kb["conditions"][cond], "raw": similarity, "matched": document}
    return sorted(best.values(), key=lambda hit: hit["raw"], reverse=True)[:k]
