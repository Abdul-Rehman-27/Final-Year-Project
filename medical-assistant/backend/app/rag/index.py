"""Build (or check) the ChromaDB knowledge-base index with the real multilingual-e5-small model.

    python -m app.rag.index                 download the model if needed, build the index if missing or stale, self-test it
    python -m app.rag.index --rebuild       force a full rebuild
    python -m app.rag.index --check         report whether the index matches the knowledge base (does not load the model)
    python -m app.rag.index --model-path D  use a model folder you downloaded yourself (offline machines)
    python -m app.rag.index --chroma-path D store the index in D (default: medical-assistant/backend/data/chroma, or RAG_CHROMA_PATH)

Run it from medical-assistant/backend. It never falls back to keyword matching: if the model or ChromaDB fails, it fails loudly.
"""
import argparse
import os
import sys
import time

from app.rag import vector_store
from app.rag.embedder import MODEL_ID, E5Embedder
from app.rag.retrieve import load_kb


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rebuild", action="store_true", help="drop and rebuild the index")
    parser.add_argument("--check", action="store_true", help="only report index status")
    parser.add_argument("--model-path", help="local folder with a downloaded copy of the model")
    parser.add_argument("--chroma-path", help="ChromaDB storage folder")
    parser.add_argument("--no-download", action="store_true", help="do not download the model; use the local cache only")
    args = parser.parse_args(argv)

    if args.chroma_path:
        os.environ["RAG_CHROMA_PATH"] = args.chroma_path
    path = vector_store.chroma_path()
    kb = load_kb()
    passages = vector_store.build_passages(kb)
    print(f"Knowledge base: {len(kb['conditions'])} conditions -> {len(passages)} passages. ChromaDB path: {path}")

    client = vector_store.open_client(path)
    if args.check:
        fresh = vector_store.index_matches(client, kb, MODEL_ID)
        print(f"Index for {MODEL_ID} matches the knowledge base: {'YES' if fresh else 'NO (run: python -m app.rag.index)'}")
        return 0 if fresh else 1

    embedder = E5Embedder(model_path=args.model_path, allow_download=not args.no_download)
    print(f"Loading {MODEL_ID} ({'local cache only' if args.no_download else 'downloads on first run, about 470 MB'}) ...")
    started = time.time()
    try:
        embedder.ensure_loaded()
    except Exception as error:
        print(f"\nFAILED to load the embedding model: {type(error).__name__}: {error}\nNo index was built. See RAG_SETUP.md.", file=sys.stderr)
        return 2
    print(f"Model ready in {time.time() - started:.1f}s. Indexing ...")
    started = time.time()
    collection = vector_store.ensure_index(client, kb, embedder, force=args.rebuild)
    print(f"Index ready: {collection.count()} passages in {time.time() - started:.1f}s (collection '{vector_store.COLLECTION}').")

    # Self-test through the real vector path (no fallback exists in this command).
    for query in ("chest pain", "سینے میں درد", "seene mein dard"):
        top = vector_store.search(collection, embedder.embed_queries([query])[0], kb, 1)[0]
        print(f"  self-test  {query!r:22} -> {top['entry']['condition']} ({top['entry']['specialty']})  cosine={top['raw']:.3f}")
    print("Done. Next: python -m app.rag.probe   (calibrate the confidence threshold with the real model)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
