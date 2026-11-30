"""Read-only health of the vector database (ChromaDB). Counts only: no stored text or patient data is returned.

Never creates the index folder and never loads the embedding model, so calling it is cheap and has no side effects.
"""
import asyncio
import time


def _check() -> dict:
    start = time.perf_counter()
    out: dict = {"engine": "chromadb"}
    try:
        import chromadb  # noqa: F401
    except Exception:
        return {**out, "status": "disabled", "reason": "chromadb_not_installed", "latency_ms": 0}
    from app.rag.vector_store import chroma_path

    path = chroma_path()
    out["path_exists"] = path.exists()
    if not path.exists():
        return {**out, "status": "not_indexed", "reason": "index_folder_missing", "collections": [], "total_vectors": 0, "latency_ms": int((time.perf_counter() - start) * 1000)}
    try:
        import chromadb as _c
        from chromadb.config import Settings

        client = _c.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))
        client.heartbeat()
        collections = []
        for item in client.list_collections():
            name = getattr(item, "name", item)
            collections.append({"name": name, "count": client.get_collection(name, embedding_function=None).count()})
        total = sum(c["count"] for c in collections)
        status = "ok" if total > 0 else "not_indexed"
        res = {**out, "status": status, "collections": collections, "total_vectors": total}
        if status == "not_indexed":
            res["reason"] = "no_vectors"
    except Exception as exc:
        res = {**out, "status": "error", "error": type(exc).__name__}
    res["latency_ms"] = int((time.perf_counter() - start) * 1000)
    return res


async def vector_health() -> dict:
    return await asyncio.to_thread(_check)
