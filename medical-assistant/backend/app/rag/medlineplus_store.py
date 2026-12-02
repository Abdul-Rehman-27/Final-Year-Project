"""Phase 3: the MedlinePlus ChromaDB collection (`medlineplus_topics`). Separate from `kb_conditions`, `patient_records` and `doctor_directory`:
this module never reads or writes those, and nothing in the active chat flow imports it yet.

Repeatable by construction:
  - chunk ids are deterministic (`mplus:<topic id>:<n>`), and every write is an upsert, so running ingestion twice never duplicates a record;
  - each chunk carries `content_hash` (text + metadata + chunker version). A chunk whose stored hash is unchanged is not re-embedded;
  - a chunk that is no longer produced (topic removed, or the topic now has fewer chunks) is deleted;
  - if the embedding model or the format version changed, the collection is dropped and rebuilt, because vectors from two models must never mix.
Embeddings come from the embedder it is given (production: `E5Embedder`, multilingual-e5-small, with the passage prefix added by the embedder).
"""
from __future__ import annotations

from app.rag.medlineplus import Chunk

COLLECTION = "medlineplus_topics"
FORMAT_VERSION = 1
BATCH = 64


def open_collection(client, model_name: str, force: bool = False):
    """(collection, rebuilt). Created when missing; dropped and recreated when the model / format changed or `force` is set."""
    rebuilt = False
    try:
        collection = client.get_collection(COLLECTION, embedding_function=None)
        meta = collection.metadata or {}
        if force or meta.get("model") != model_name or meta.get("format") != FORMAT_VERSION:
            client.delete_collection(COLLECTION)
            collection, rebuilt = None, True
    except Exception:
        collection = None
    if collection is None:
        collection = client.create_collection(COLLECTION, embedding_function=None, metadata={"hnsw:space": "cosine", "model": model_name, "format": FORMAT_VERSION, "source": "MedlinePlus"})
    return collection, rebuilt


def stored_hashes(collection) -> dict[str, str]:
    """{chunk id: content_hash} for everything currently stored (paged: Chroma limits one get)."""
    found: dict[str, str] = {}
    offset = 0
    while True:
        page = collection.get(include=["metadatas"], limit=1000, offset=offset)
        if not page["ids"]:
            break
        for chunk_id, meta in zip(page["ids"], page["metadatas"]):
            found[chunk_id] = (meta or {}).get("content_hash", "")
        offset += len(page["ids"])
    return found


def sync(collection, chunks: list[Chunk], embedder, batch: int = BATCH) -> dict:
    """Bring the collection to exactly `chunks`. Returns counts: added, updated, unchanged, deleted, failed, errors."""
    existing = stored_hashes(collection)
    wanted = {chunk.id for chunk in chunks}
    todo = [c for c in chunks if existing.get(c.id) != c.metadata["content_hash"]]
    added = sum(1 for c in todo if c.id not in existing)
    stale = [chunk_id for chunk_id in existing if chunk_id not in wanted]
    report = {"added": 0, "updated": 0, "unchanged": len(chunks) - len(todo), "deleted": 0, "failed": 0, "errors": []}
    for start in range(0, len(todo), batch):
        part = todo[start:start + batch]
        try:
            vectors = embedder.embed_passages([c.embed_text for c in part])
            collection.upsert(ids=[c.id for c in part], documents=[c.document for c in part], embeddings=vectors, metadatas=[c.metadata for c in part])
            new = sum(1 for c in part if c.id not in existing)
            report["added"] += new
            report["updated"] += len(part) - new
        except Exception as error:  # recorded, and the remaining batches still run
            report["failed"] += len(part)
            report["errors"].append({"chunk_ids": [c.id for c in part][:3] + (["..."] if len(part) > 3 else []), "problem": f"{type(error).__name__}: {error}"})
    if stale:
        for start in range(0, len(stale), 500):
            collection.delete(ids=stale[start:start + 500])
        report["deleted"] = len(stale)
    report["planned_added"] = added
    return report


def search(collection, query_vector: list[float], k: int = 5, kind: str | None = "content") -> list[dict]:
    """Top-k chunks, best first: [{id, document, metadata, similarity}]. `similarity` is cosine in [-1, 1]. `kind` None searches every chunk kind."""
    count = collection.count()
    if count == 0:
        return []
    query = {"query_embeddings": [query_vector], "n_results": min(k, count), "include": ["documents", "metadatas", "distances"]}
    if kind:
        query["where"] = {"kind": kind}
    result = collection.query(**query)
    return [
        {"id": chunk_id, "document": document, "metadata": meta, "similarity": 1.0 - float(distance)}
        for chunk_id, document, meta, distance in zip(result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0])
    ]


def search_topics(collection, query_vector: list[float], k: int = 5, pool: int = 40) -> list[dict]:
    """Top-k distinct topics (best chunk of each, aliases chunks included): [{topic_id, title, url, similarity, chunk}]. For retrieval checks."""
    best: dict[str, dict] = {}
    for hit in search(collection, query_vector, k=pool, kind=None):
        topic = hit["metadata"]["topic_id"]
        if topic not in best:
            best[topic] = {"topic_id": topic, "title": hit["metadata"]["title"], "url": hit["metadata"]["url"], "similarity": hit["similarity"], "chunk": hit}
    return list(best.values())[:k]
