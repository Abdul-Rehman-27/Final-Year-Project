"""Phase 6: the search service behind the `search_my_records` and `search_doctors` tools.

Order of every call (each step is a requirement from the plan):
  1. An ID-shaped query (LAB-0001, RX 5, #123, a booking number, "report 12") is refused BEFORE the embedder or the store is touched. Exact ids
     and names are SQL lookups (get_lab_report, list_my_prescriptions, find_doctors).
  2. The patient filter is the server's verified patient number. A patient id in the model's arguments never reaches this module (the agent
     drops undeclared arguments); an empty or invalid patient number is refused by the store before any query.
  3. The store returns refs and scores only. Every ref is re-read from the hospital database for THIS patient (row exists, belongs to the patient,
     report still `ready`). A ref that fails is dropped.
  4. What the patient reads (and what the model sees) is built from the re-read rows by `records` wording tables, never from the vector store.
  5. Logs hold counts only: never the query, never record text.
"""
from __future__ import annotations

import logging

from app import records
from app.core import settings
from app.rag.records_store import EmptyPatientFilter, RecordIndex, looks_like_id

logger = logging.getLogger(__name__)

ID_REFUSAL = {"error": "use_exact_lookup",
              "next": "This looks like an exact number or id. Do not search by meaning. Use list_my_lab_reports and get_lab_report for a report, "
                      "list_my_prescriptions for a prescription, find_doctors for a doctor's name."}


class RecordSearch:
    def __init__(self, connector, index: RecordIndex, max_results: int | None = None, min_score: float | None = None):
        self.connector = connector
        self.index = index
        self.max_results = max_results if max_results is not None else settings.RECORD_SEARCH_MAX_RESULTS
        self.min_score = min_score if min_score is not None else settings.RECORD_SEARCH_MIN_SCORE

    # ---- the patient's own records (portal mode only; the caller passes the verified patient number)
    def search_records(self, patient_number, query: str, language: str) -> dict:
        query = (query or "").strip()
        if not query:
            return {"error": "empty_query"}
        if looks_like_id(query):
            logger.info("record_search refused=id_shaped")
            return dict(ID_REFUSAL)
        try:
            vector = self.index.embedder.embed_queries([query])[0]
            found = self.index.query_patient(patient_number, vector, k=self.max_results * 2)
        except EmptyPatientFilter:
            logger.info("record_search refused=empty_patient_filter")
            return {"error": "not_available"}
        scored = [h for h in found["hits"] if h["score"] >= self.min_score]
        verified = self.connector.verify_records(int(patient_number), [h["ref"] for h in scored])   # rule 3: the database decides what is still visible
        checked = verified[:self.max_results]
        logger.info("record_search hits=%d below_score=%d store_dropped=%d db_dropped=%d shown=%d", len(found["hits"]), len(found["hits"]) - len(scored),
                    found["dropped"], len(scored) - len(verified), len(checked))
        w = records.words(language)
        if not checked:
            return {"matches": [], "shown_to_patient": w["search_none"],
                    "next": "Nothing matched. Answer with one short message. You may offer to list the patient's reports or prescriptions."}
        lines = [w["search_title"]]
        for item in checked:
            if item["kind"] == "lab":
                lines.append("• " + w["lab_title"].format(no=item["number"] or f"#{item['id']}", test=item["name"], date=item["date"]))
            else:
                lines.append("• " + w["rx_title"].format(no=item["number"] or f"#{item['id']}", doctor=item["doctor_name"], date=item["date"], status=w["rx_status"].get(item["status"], item["status"])))
        return {"matches": [{"kind": i["kind"], "id": i["id"], "number": i["number"], "name": i["name"], "date": i["date"]} for i in checked],
                "shown_to_patient": "\n".join(lines),
                "next": "The app shows the matches. Answer with one short message. To open a report call get_lab_report with its id; for prescriptions call list_my_prescriptions."}

    # ---- public doctor directory (no patient data in this collection)
    def search_doctors(self, query: str) -> list[dict]:
        """Doctors whose public profile is close in meaning to the query, re-checked against the live bookable list. Returns doctor rows (id, name, ...)."""
        query = (query or "").strip()
        if not query or looks_like_id(query):
            return []
        vector = self.index.embedder.embed_queries([query])[0]
        refs = [h["ref"] for h in self.index.query_doctors(vector, k=self.max_results * 2) if h["score"] >= self.min_score]
        live = {f"doc:{d['id']}": d for d in self.connector.doctors()}
        out = [live[ref] for ref in refs if ref in live][:self.max_results]
        logger.info("doctor_search hits=%d verified=%d", len(refs), len(out))
        return out


def build_search_service(connector):
    """The service when record search is switched on and its parts are installed; None otherwise (the tools are then not offered)."""
    if not settings.RECORD_SEARCH_ENABLED or not connector or not connector.configured:
        return None
    try:
        from app.rag import vector_store
        from app.rag.embedder import E5Embedder
        return RecordSearch(connector, RecordIndex(vector_store.open_client(vector_store.chroma_path()), E5Embedder()))
    except Exception as error:   # chromadb / sentence-transformers missing: the agent still works without these tools
        logger.warning("record search is on but not available: %s", type(error).__name__)
        return None


_cache: dict = {}


def get_search_service(connector):
    """`build_search_service` once per connector (opening Chroma on every chat message would be slow). A failed build is retried on the next call."""
    if not settings.RECORD_SEARCH_ENABLED:
        return None
    key = id(connector)
    if key not in _cache:
        service = build_search_service(connector)
        if service is None:
            return None
        _cache[key] = service
    return _cache[key]
