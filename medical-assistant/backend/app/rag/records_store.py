"""Phase 6: vector search over a patient's own records and over the public doctor directory, with isolation.

What goes in a collection (and what never does):
  - `patient_records`  one vector per READY lab/radiology report and per prescription. Metadata: patient_id, kind, ref. NO text is stored in Chroma
                       (no `documents`): the store holds vectors, ids and these three metadata fields only.
  - `doctor_directory` one vector per bookable doctor (name, department, specialty: public data). Metadata: ref.
  Allergies are never indexed (read live from SQL). Non-ready reports, history, file bytes and doctor-private notes never reach this module.

Isolation rules enforced HERE (the caller adds the database re-check, see `app/record_search.py`):
  1. `query_patient` builds the patient filter itself from the id it is given; an empty, missing or non-numeric id raises `EmptyPatientFilter`
     BEFORE any query is sent. A filter can never come from the model.
  2. Every returned hit is checked again: its stored `patient_id` must equal the caller's, or it is dropped (and counted).
  3. The two collections have different names and different query functions. The doctor query has no patient filter and cannot reach the records
     collection; the records query always has one.
  4. Results are `{ref, score}` only. No text leaves this module.
Exact ids and names (report numbers, prescription numbers, booking numbers, doctor names) never go to the vector store: `looks_like_id` refuses them.
"""
from __future__ import annotations

import hashlib
import logging
import re

logger = logging.getLogger(__name__)

RECORDS_COLLECTION = "patient_records"
DOCTORS_COLLECTION = "doctor_directory"
FORMAT_VERSION = 1

# ---- exact-id detection (these go to SQL, never to vectors)
_ID_TOKEN = re.compile(r"(?<![A-Za-z0-9])(?:(?:lab|rad|rx|apt|appt|bk|bkg|tk|tok)[-_ #]?\d+|[A-Za-z]{1,5}[-_ #]?\d{2,}|\d{3,}|#\d+)(?![A-Za-z0-9])", re.I)
_ID_WORD = re.compile(r"\b(?:report|prescription|rx|appointment|booking|token|lab|rad|no|number|id)\b[\s#:.\-]*\d+", re.I)


def looks_like_id(query: str) -> bool:
    """True when the query contains a report / prescription / appointment / booking number or an id: LAB-0001, RAD 12, rx5, #123, 4821, "report 12"."""
    text = query or ""
    return bool(_ID_TOKEN.search(text) or _ID_WORD.search(text))


class EmptyPatientFilter(ValueError):
    """The patient filter was empty or invalid, so no query was sent."""


def _patient_key(patient_id) -> str:
    if isinstance(patient_id, bool):
        raise EmptyPatientFilter("patient id missing")
    text = str(patient_id if patient_id is not None else "").strip()
    if not text.isdigit() or int(text) <= 0:
        raise EmptyPatientFilter("patient id missing")
    return str(int(text))


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


class RecordIndex:
    """Both collections on one Chroma client. `embedder` has `name`, `embed_queries(list)` and `embed_passages(list)`."""

    def __init__(self, client, embedder):
        self.client = client
        self.embedder = embedder
        if getattr(embedder, "TEST_ONLY", False):
            import os
            if "PYTEST_CURRENT_TEST" not in os.environ:
                raise RuntimeError("a TEST_ONLY embedder cannot be used outside pytest")

    def _collection(self, name: str):
        return self.client.get_or_create_collection(
            name, embedding_function=None,
            metadata={"hnsw:space": "cosine", "model": self.embedder.name, "format": FORMAT_VERSION, "kind": name})

    @property
    def records(self):
        return self._collection(RECORDS_COLLECTION)

    @property
    def doctors(self):
        return self._collection(DOCTORS_COLLECTION)

    # ---- records
    def upsert_records(self, items: list[dict]) -> int:
        """items: [{ref, patient_id, kind, text}]. Text is embedded and then discarded; only the vector and the metadata are stored."""
        items = [i for i in items if (i.get("text") or "").strip()]
        if not items:
            return 0
        collection = self.records
        for start in range(0, len(items), 64):
            chunk = items[start:start + 64]
            collection.upsert(
                ids=[i["ref"] for i in chunk],
                embeddings=self.embedder.embed_passages([i["text"] for i in chunk]),
                metadatas=[{"patient_id": _patient_key(i["patient_id"]), "kind": i["kind"], "ref": i["ref"], "h": content_hash(i["text"])} for i in chunk])
        return len(items)

    def stored_records(self, patient_id=None) -> dict[str, dict]:
        """{ref: metadata} of what is stored, for one patient or (sync job) all."""
        where = {"patient_id": _patient_key(patient_id)} if patient_id is not None else None
        got = self.records.get(where=where, include=["metadatas"])
        return {ref: meta for ref, meta in zip(got["ids"], got["metadatas"])}

    def delete_records(self, refs: list[str]) -> None:
        if refs:
            self.records.delete(ids=list(refs))

    def query_patient(self, patient_id, query_vector: list[float], k: int = 8) -> dict:
        """Nearest records of ONE patient. Returns {hits: [{ref, score}], dropped: n}. Raises EmptyPatientFilter without querying."""
        key = _patient_key(patient_id)            # rule 1: refuse before any query
        collection = self.records
        count = collection.count()
        if count == 0:
            return {"hits": [], "dropped": 0}
        result = collection.query(query_embeddings=[query_vector], n_results=min(max(k, 1), count), where={"patient_id": key}, include=["metadatas", "distances"])
        hits, dropped = [], 0
        for ref, meta, distance in zip(result["ids"][0], result["metadatas"][0], result["distances"][0]):
            if str((meta or {}).get("patient_id")) != key:   # rule 2: never trust the store's own filtering alone
                dropped += 1
                continue
            hits.append({"ref": ref, "score": round(1.0 - float(distance), 4)})
        return {"hits": hits, "dropped": dropped}

    # ---- doctor directory (public data only)
    def upsert_doctors(self, doctors: list[dict]) -> int:
        items = [d for d in doctors if d.get("id") is not None]
        if not items:
            return 0
        collection = self.doctors
        for start in range(0, len(items), 64):
            chunk = items[start:start + 64]
            texts = [f"{d['department']}. {d.get('specialty') or ''}. {d['name']}".strip() for d in chunk]
            collection.upsert(ids=[f"doc:{d['id']}" for d in chunk], embeddings=self.embedder.embed_passages(texts),
                              metadatas=[{"ref": f"doc:{d['id']}", "kind": "doctor", "h": content_hash(t)} for d, t in zip(chunk, texts)])
        return len(items)

    def stored_doctors(self) -> set[str]:
        return set(self.doctors.get(include=[])["ids"])

    def delete_doctors(self, refs: list[str]) -> None:
        if refs:
            self.doctors.delete(ids=list(refs))

    def query_doctors(self, query_vector: list[float], k: int = 6) -> list[dict]:
        collection = self.doctors
        count = collection.count()
        if count == 0:
            return []
        result = collection.query(query_embeddings=[query_vector], n_results=min(max(k, 1), count), include=["metadatas", "distances"])
        return [{"ref": ref, "score": round(1.0 - float(distance), 4)} for ref, distance in zip(result["ids"][0], result["distances"][0])]


# ---- sync (Postgres -> vectors). Removes vectors for anything no longer patient-visible; the per-hit re-check covers any delay.
def sync_records(connector, index: RecordIndex, patient_id: int | None = None) -> dict:
    visible = {item["ref"]: item for item in connector.searchable_records(patient_id) if (item["text"] or "").strip()}
    stored = index.stored_records(patient_id)
    stale = [ref for ref in stored if ref not in visible]
    # a vector whose owner changed in the database is rewritten (the metadata would otherwise keep the old patient)
    changed = [item for ref, item in visible.items()
               if ref not in stored or stored[ref].get("h") != content_hash(item["text"]) or str(stored[ref].get("patient_id")) != str(item["patient_id"])]
    index.delete_records(stale)
    index.upsert_records(changed)
    logger.info("record_sync visible=%d added_or_updated=%d removed=%d", len(visible), len(changed), len(stale))
    return {"visible": len(visible), "upserted": len(changed), "removed": len(stale)}


def sync_doctors(connector, index: RecordIndex) -> dict:
    current = {f"doc:{d['id']}": d for d in connector.doctors()}
    stale = [ref for ref in index.stored_doctors() if ref not in current]
    index.delete_doctors(stale)
    index.upsert_doctors(list(current.values()))
    logger.info("doctor_sync doctors=%d removed=%d", len(current), len(stale))
    return {"doctors": len(current), "removed": len(stale)}
