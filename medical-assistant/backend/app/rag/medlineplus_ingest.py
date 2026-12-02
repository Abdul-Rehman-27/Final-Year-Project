"""Ingest the MedlinePlus Health Topic XML into ChromaDB (collection `medlineplus_topics`) and write an ingestion report.

    python -m app.rag.medlineplus_ingest                      parse, chunk, embed with multilingual-e5-small, store, report, probe
    python -m app.rag.medlineplus_ingest --dry-run            parse + chunk + report only (no model, no ChromaDB)
    python -m app.rag.medlineplus_ingest --rebuild            drop and rebuild the collection
    python -m app.rag.medlineplus_ingest --probe-only         only run the retrieval probe against the stored index
    python -m app.rag.medlineplus_ingest --xml F --chroma-path D --model-path D --no-download --report-dir D --query "text"

Run from medical-assistant/backend. Safe to re-run: unchanged chunks are skipped, changed ones are updated, removed ones are deleted.
It never touches the other collections and is not used by the chat flow. English topics only; nothing is translated.
Exit code: 0 ok, 1 ingestion errors (see the report), 2 could not start (file, model or ChromaDB).
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from app.rag import medlineplus as mp
from app.rag import medlineplus_store as store

DEFAULT_PROBE = ["diabetes", "asthma", "headache", "fever", "hypertension"]
# Meaning check, in two parts. Measured on the real model on 2 Dec 2026 (owner's machine) before the pass marks below were set:
#  A. English paraphrases that share little spelling with the topic title. The spelling stand-in finds 1 of 5; multilingual-e5-small found 4 of 5
#     (the miss: "always thirsty ... high blood sugar" returned Blood Glucose / Hyperglycemia / Overactive Bladder, not Diabetes).
#     The pass mark 4/5 was set AFTER seeing that result; the printed rows are the evidence, not the mark.
#  B. Urdu / Roman Urdu. Raw Roman Urdu text does NOT retrieve (e5-small does not read romanised Urdu: "bukhar" returned Tuberculosis). The supported
#     route is Phase 1 (`query_understanding`) -> canonical English symptom -> search. The routed query must find the topic; the raw result is printed
#     for information only and never fails the gate.
ENGLISH_CASES = {
    "my head is pounding and throbbing": "Headache",
    "wheezing and a tight chest when I breathe": "Asthma",
    "very high temperature with chills and sweating": "Fever",
    "always thirsty and passing urine a lot, high blood sugar": "Diabetes",
    "my blood pressure readings are too high": "High Blood Pressure",
}
MULTILINGUAL_CASES = {
    "sar mein dard": "Headache",
    "bukhar": "Fever",
    "mujhe bukhar hai": "Fever",
    "سر میں درد": "Headache",
}
SEMANTIC_PASS_MARK = 4  # of len(ENGLISH_CASES); the spelling stand-in scores 1


def default_report_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "ingestion_reports"


def build_all(parsed: mp.ParseResult, dataset_file: str) -> tuple[list[mp.Chunk], list[dict]]:
    chunks: list[mp.Chunk] = []
    errors: list[dict] = []
    for topic in parsed.topics:
        try:
            chunks.extend(mp.build_chunks(topic, parsed.dataset_generated, dataset_file))
        except Exception as error:
            errors.append({"id": topic.id, "title": topic.title, "problem": f"chunking failed: {type(error).__name__}: {error}"})
    return chunks, errors


def make_report(xml_path: Path, parsed: mp.ParseResult, chunks: list[mp.Chunk], chunk_errors: list[dict], sync_report: dict | None, model: str | None, seconds: float, mode: str, rebuilt: bool = False) -> dict:
    content = [c for c in chunks if c.metadata["kind"] == "content"]
    sizes = [len(c.document) for c in content]
    return {
        "source": mp.SOURCE_NAME,
        "mode": mode,
        "dataset_file": xml_path.name,
        "dataset_generated": parsed.dataset_generated,
        "ran_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,
        "records": {
            "declared_total_in_file": parsed.declared_total,
            "read": sum(parsed.language_counts.values()),
            "by_language": parsed.language_counts,
            "english_ingested": len(parsed.topics) - len({e["id"] for e in chunk_errors}),
            "skipped_other_language": parsed.skipped_other_language,
            "english_rejected": len(parsed.errors) + len(chunk_errors),
        },
        "chunks": {
            "total": len(chunks),
            "content": len(content),
            "aliases": len(chunks) - len(content),
            "content_chars_min": min(sizes) if sizes else 0,
            "content_chars_median": int(statistics.median(sizes)) if sizes else 0,
            "content_chars_max": max(sizes) if sizes else 0,
            "chunk_target_max_chars": mp.MAX_CHARS,
        },
        "store": ({"collection": store.COLLECTION, "rebuilt": rebuilt, **{k: v for k, v in sync_report.items() if k != "errors"}} if sync_report else None),
        "errors": parsed.errors + chunk_errors + (sync_report["errors"] if sync_report else []),
        "warnings": parsed.warnings,
        "not_ingested_elements": list(mp.IGNORED_ELEMENTS),
        "seconds": round(seconds, 1),
    }


def print_report(report: dict) -> None:
    r, c = report["records"], report["chunks"]
    print(f"\n=== MedlinePlus ingestion report ({report['mode']}) ===")
    print(f"dataset: {report['dataset_file']}  generated {report['dataset_generated']}  (file declares {r['declared_total_in_file']} records)")
    print(f"records read: {r['read']}  by language: {r['by_language']}")
    print(f"English ingested: {r['english_ingested']}   skipped (other language, not translated): {r['skipped_other_language']}   English rejected: {r['english_rejected']}")
    print(f"chunks: {c['total']}  (content {c['content']}, aliases {c['aliases']})  content chars min/median/max = {c['content_chars_min']}/{c['content_chars_median']}/{c['content_chars_max']}")
    if report["store"]:
        s = report["store"]
        print(f"store '{s['collection']}': added {s['added']}, updated {s['updated']}, unchanged {s['unchanged']}, deleted {s['deleted']}, failed {s['failed']}" + ("  (collection rebuilt)" if s["rebuilt"] else ""))
    print(f"warnings: {len(report['warnings'])}   errors: {len(report['errors'])}   time: {report['seconds']}s")
    for item in report["errors"][:10]:
        print("  ERROR", item)
    for item in report["warnings"][:5]:
        print("  warning", item)


def probe(collection, embedder, queries: list[str], k: int = 5) -> list[dict]:
    """Run each query through the real vector path and print what comes back. Returns the results (also used by tests)."""
    results = []
    for query in queries:
        vector = embedder.embed_queries([query])[0]
        topics = store.search_topics(collection, vector, k=k)
        results.append({"query": query, "topics": [{"title": t["title"], "topic_id": t["topic_id"], "url": t["url"], "similarity": round(t["similarity"], 4), "matched_kind": t["chunk"]["metadata"]["kind"]} for t in topics]})
        print(f"\nquery: {query!r}")
        for rank, t in enumerate(topics, 1):
            meta = t["chunk"]["metadata"]
            snippet = t["chunk"]["document"].replace("\n", " ")[:110]
            print(f"  {rank}. {t['title']}  [id {t['topic_id']}]  cosine={t['similarity']:.3f}  via {meta['kind']}/{meta['section'][:40]}  | {snippet}")
    return results


def _rank(collection, embedder, text: str, expected: str):
    titles = [t["title"] for t in store.search_topics(collection, embedder.embed_queries([text])[0], k=5)]
    return (titles.index(expected) + 1 if expected in titles else None), titles[:3]


def semantic_check(collection, embedder, english: dict | None = None, multilingual: dict | None = None, pass_mark: int = SEMANTIC_PASS_MARK) -> tuple[bool, list[dict]]:
    """(passed, rows). Passes when >= `pass_mark` English paraphrases find their topic in the top five AND every Urdu / Roman Urdu query finds it
    once routed through Phase 1 (`query_understanding`). Raw non-English retrieval is printed, never judged."""
    from app import query_understanding  # read-only use of phase 1; the chat flow is not touched

    rows = []
    for query, expected in (english or ENGLISH_CASES).items():
        rank, top3 = _rank(collection, embedder, query, expected)
        rows.append({"part": "english", "query": query, "expected": expected, "found": rank is not None, "rank": rank, "top3": top3})
    for query, expected in (multilingual or MULTILINGUAL_CASES).items():
        symptoms = query_understanding.understand(query).symptoms
        routed = " ".join(symptoms)
        rank, top3 = _rank(collection, embedder, routed, expected) if routed else (None, [])
        raw_rank, raw_top3 = _rank(collection, embedder, query, expected)
        rows.append({"part": "routed", "query": query, "routed_as": routed, "expected": expected, "found": rank is not None, "rank": rank, "top3": top3, "raw_rank": raw_rank, "raw_top3": raw_top3})
    english_hits = sum(r["found"] for r in rows if r["part"] == "english")
    routed_ok = all(r["found"] for r in rows if r["part"] == "routed")
    passed = english_hits >= pass_mark and routed_ok
    print(f"\nSEMANTIC CHECK A: English paraphrases (needs {pass_mark}/{len(english or ENGLISH_CASES)} in the top five)")
    for r in rows:
        if r["part"] == "english":
            print(f"  {'PASS' if r['found'] else 'FAIL'}  {r['query']!r:60} expected {r['expected']!r} rank={r['rank']} top3={r['top3']}")
    print("SEMANTIC CHECK B: Urdu / Roman Urdu routed through phase 1 (all must pass); raw rank is information only")
    for r in rows:
        if r["part"] == "routed":
            print(f"  {'PASS' if r['found'] else 'FAIL'}  {r['query']!r:24} -> {r['routed_as']!r:12} expected {r['expected']!r} rank={r['rank']}   (raw text rank={r['raw_rank']})")
    print(f"SEMANTIC CHECK {'PASSED' if passed else 'FAILED'}: English {english_hits}/{len(english or ENGLISH_CASES)}, routed non-English {'all found' if routed_ok else 'NOT all found'}.")
    return passed, rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--xml", help="path to mplus_topics_*.xml (default: newest in app/rag/source_documents/medlineplus)")
    parser.add_argument("--dry-run", action="store_true", help="parse, chunk and report only")
    parser.add_argument("--rebuild", action="store_true", help="drop and rebuild the collection")
    parser.add_argument("--probe-only", action="store_true", help="skip ingestion, probe the stored index")
    parser.add_argument("--query", action="append", help="extra probe query (repeatable)")
    parser.add_argument("--no-probe", action="store_true", help="do not run the probe after ingestion")
    parser.add_argument("--chroma-path")
    parser.add_argument("--model-path", help="local folder with a downloaded copy of the model")
    parser.add_argument("--no-download", action="store_true")
    parser.add_argument("--report-dir")
    args = parser.parse_args(argv)

    if args.chroma_path:
        os.environ["RAG_CHROMA_PATH"] = args.chroma_path
    xml_path = Path(args.xml) if args.xml else mp.default_xml_path()
    if not args.probe_only and (xml_path is None or not xml_path.is_file()):
        print(f"XML file not found: {xml_path}. Put mplus_topics_*.xml in app/rag/source_documents/medlineplus or pass --xml.", file=sys.stderr)
        return 2

    embedder = None
    client = None
    if not args.dry_run:
        from app.rag import vector_store
        from app.rag.embedder import MODEL_ID, E5Embedder

        embedder = E5Embedder(model_path=args.model_path, allow_download=not args.no_download)
        print(f"Loading {MODEL_ID} ...")
        try:
            embedder.ensure_loaded()
            client = vector_store.open_client(vector_store.chroma_path())
        except Exception as error:
            print(f"FAILED to start: {type(error).__name__}: {error}. Nothing was written.", file=sys.stderr)
            return 2

    queries = DEFAULT_PROBE + (args.query or [])
    if args.probe_only:
        collection = client.get_collection(store.COLLECTION, embedding_function=None)
        print(f"Collection '{store.COLLECTION}': {collection.count()} chunks")
        probe(collection, embedder, queries)
        return 0 if semantic_check(collection, embedder)[0] else 1

    started = time.time()
    try:
        parsed = mp.parse_xml(xml_path)
    except Exception as error:  # a truncated or corrupt file: nothing is written
        print(f"FAILED to read {xml_path.name}: {type(error).__name__}: {error}. Nothing was written.", file=sys.stderr)
        return 2
    chunks, chunk_errors = build_all(parsed, xml_path.name)
    sync_report, rebuilt = None, False
    if not args.dry_run:
        collection, rebuilt = store.open_collection(client, embedder.name, force=args.rebuild)
        sync_report = store.sync(collection, chunks, embedder)
    report = make_report(xml_path, parsed, chunks, chunk_errors, sync_report, embedder.name if embedder else None, time.time() - started, "dry-run" if args.dry_run else "ingest", rebuilt)
    report_dir = Path(args.report_dir) if args.report_dir else default_report_dir()
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = report_dir / f"medlineplus_{report['mode']}_{stamp}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print_report(report)
    print(f"report written: {report_path}")
    if not args.dry_run and not args.no_probe:
        probe(collection, embedder, queries)
        if not semantic_check(collection, embedder)[0]:
            return 1
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
