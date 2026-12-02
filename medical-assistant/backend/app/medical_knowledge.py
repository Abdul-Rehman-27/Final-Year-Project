"""Phase 4: the service behind the `search_medical_knowledge` tool (MedlinePlus index built in phase 3).

Rules (each one comes from what phase 3 measured on the real multilingual-e5-small):
  1. Non-English patient text (Roman Urdu AND Urdu script) is NEVER embedded. e5-small does not retrieve from it. For a non-English patient the
     query is built by the SERVER from the canonical English symptoms phase 1 found (`query_understanding.CANONICAL_SYMPTOMS`), taken from the
     stored medical context. The model's own `query` argument is used only when the patient wrote English, and only if it is plain English letters.
  2. One search per symptom (at most MAX_QUERIES). The best topic is identified from ANY chunk (title / alias chunks hit short queries best); the
     evidence is then that topic's own CONTENT chunks, so boilerplate shared by related topics cannot win on its own.
  3. A canonical symptom is resolved by SYMPTOM_TOPICS (cosine cannot separate right from wrong: see the comment there). Other English text is ranked by cosine
     and accepted only at `min_similarity` (and `min_margin` when set). Below it the tool says "no match": no source is invented.
  4. Text and links come from the stored MedlinePlus chunks, never from the model. Logs hold counts only: never the query, never chunk text.
"""
from __future__ import annotations

import logging
import re

from app import medical_safety
from app.core import settings
from app.query_understanding import CANONICAL_SYMPTOMS
from app.rag import medlineplus_store

logger = logging.getLogger(__name__)

SOURCE_NAME = "MedlinePlus.gov"
MAX_QUERIES = 3
_LATIN_QUERY = re.compile(r"^[A-Za-z0-9 ,.'()/&+%-]{2,120}$")
# Calibration on the real model (2 Dec 2026) showed that cosine cannot separate right from wrong topics for a bare symptom name: margins were 0.002-0.05 and
# a wrong top-1 (loss of appetite -> Obesity, 0.865) scored above several correct ones; "cough" -> Whooping Cough, "body ache" -> Abdominal Pain,
# "toothache" -> Tooth Decay were also wrong. The symptom list is closed (CANONICAL_SYMPTOMS), so each symptom is mapped to the MedlinePlus topic that
# answers it (titles checked against mplus_topics_2026-12-01.xml). A symptom with no good topic is deliberately absent: it gets NO evidence.
# Cosine ranking is kept only for an English patient's free text, behind the similarity floor.
SYMPTOM_TOPICS = {
    "headache": "Headache", "fever": "Fever", "cough": "Cough", "sore throat": "Sore Throat", "runny nose or cold": "Common Cold",
    "stomach pain": "Abdominal Pain", "nausea or vomiting": "Nausea and Vomiting", "diarrhoea": "Diarrhea", "chest pain": "Chest Pain",
    "shortness of breath": "Breathing Problems", "dizziness": "Dizziness and Vertigo", "weakness or tiredness": "Fatigue", "back pain": "Back Pain",
    "joint pain": "Joint Disorders", "body ache": "Pain", "ear pain": "Ear Disorders", "eye problem": "Eye Diseases", "toothache": "Tooth Disorders",
    "rash or itching": "Rashes", "thirst or frequent urination": "Urine and Urination", "burning urine": "Urinary Tract Infections",
    "constipation": "Constipation", "swelling": "Edema", "acidity": "Heartburn",
}      # "loss of appetite": no MedlinePlus topic for it (cosine picked Obesity)
NO_MATCH = {"matches": [], "next": "No MedlinePlus topic matched well enough. Answer from general knowledge only in cautious words, name no source and write no link. "
                                   "Say a doctor should assess it."}
NOT_AVAILABLE = {"error": "not_available"}


def canonical_queries(state: dict | None) -> list[str]:
    """Canonical English symptom names from the stored medical context (never the patient's own words)."""
    context = (state or {}).get(medical_safety.CONTEXT_KEY) or {}
    names = [s for s in (context.get("symptoms") or []) if s in CANONICAL_SYMPTOMS]
    return list(dict.fromkeys(names))[:MAX_QUERIES]


def choose_queries(language: str, model_query: str, state: dict | None) -> list[str]:
    """The strings that may be embedded for this turn. [] = nothing safe to embed."""
    query = (model_query or "").strip()
    if language == "english" and _LATIN_QUERY.match(query):
        return [query]
    return canonical_queries(state)


class MedicalKnowledge:
    def __init__(self, collection, embedder, min_similarity: float | None = None, max_topics: int | None = None, chunks_per_topic: int | None = None,
                 max_chars: int | None = None, min_margin: float | None = None):
        self.collection = collection
        self.embedder = embedder
        self.min_similarity = settings.MEDICAL_KB_MIN_SIMILARITY if min_similarity is None else min_similarity
        self.max_topics = max_topics or settings.MEDICAL_KB_MAX_TOPICS
        self.chunks_per_topic = chunks_per_topic or settings.MEDICAL_KB_CHUNKS_PER_TOPIC
        self.max_chars = max_chars or settings.MEDICAL_KB_MAX_CHARS
        self.min_margin = settings.MEDICAL_KB_MIN_MARGIN if min_margin is None else min_margin

    def _topic_chunks(self, topic_id: str, vector: list[float]) -> list[dict]:
        found = self.collection.query(query_embeddings=[vector], n_results=self.chunks_per_topic, include=["documents", "metadatas", "distances"],
                                      where={"$and": [{"topic_id": topic_id}, {"kind": "content"}]})
        rows = zip(found["documents"][0], found["metadatas"][0], found["distances"][0])
        return [{"text": doc, "chunk_index": meta.get("chunk_index", 0), "similarity": 1.0 - float(dist)} for doc, meta, dist in rows]

    def _mapped_topic(self, symptom: str) -> dict | None:
        """The topic MedlinePlus has for a canonical symptom (looked up by exact title among the content chunks), or None."""
        title = SYMPTOM_TOPICS.get(symptom)
        found = self.collection.get(where={"$and": [{"title": title}, {"kind": "content"}]}, limit=1, include=["metadatas"]) if title else None
        if not found or not found["ids"]:
            return None
        meta = found["metadatas"][0]
        return {"topic_id": meta["topic_id"], "title": meta["title"], "url": meta["url"], "similarity": None}

    def search(self, queries: list[str]) -> dict:
        """{"matches": [...], "next": ...} or NO_MATCH. Each match: source_id, title, url, source, for_query, similarity, excerpts."""
        queries = [q for q in queries if q][:MAX_QUERIES]
        if not queries:
            return dict(NO_MATCH)
        vectors = self.embedder.embed_queries(queries)
        accepted: dict[str, dict] = {}
        for query, vector in zip(queries, vectors):
            if query in CANONICAL_SYMPTOMS:             # a closed list: the mapping decides, cosine does not
                topic = self._mapped_topic(query)
                if topic and topic["topic_id"] not in accepted:
                    accepted[topic["topic_id"]] = {"topic": topic, "query": query, "vector": vector}
                continue
            topics = medlineplus_store.search_topics(self.collection, vector, k=2)
            if not topics or topics[0]["similarity"] < self.min_similarity or topics[0]["topic_id"] in accepted:
                continue
            if self.min_margin and len(topics) > 1 and topics[0]["similarity"] - topics[1]["similarity"] < self.min_margin:
                continue                      # the best topic is not clearly better than the next one: no evidence rather than a guess
            accepted[topics[0]["topic_id"]] = {"topic": topics[0], "query": query, "vector": vector}
        matches, used = [], 0
        for topic_id, item in list(accepted.items())[:self.max_topics]:
            chunks = sorted(self._topic_chunks(topic_id, item["vector"])[:self.chunks_per_topic], key=lambda c: c["chunk_index"])
            excerpts = []
            for chunk in chunks:
                if excerpts and used + len(chunk["text"]) > self.max_chars:
                    break
                excerpts.append(chunk["text"]); used += len(chunk["text"])
            if not excerpts:
                continue
            topic = item["topic"]
            matches.append({"source_id": f"S{len(matches) + 1}", "title": topic["title"], "url": topic["url"], "source": SOURCE_NAME,
                            "for_query": item["query"], "similarity": None if topic["similarity"] is None else round(topic["similarity"], 3), "excerpts": excerpts})
        logger.info("medical_knowledge queries=%d accepted=%d shown=%d", len(queries), len(accepted), len(matches))
        if not matches:
            return dict(NO_MATCH)
        return {"matches": matches, "next": "Use ONLY these excerpts for possible causes and tips. Do not add facts, doses or numbers that are not in them. Never write a link or "
                                            "a source name yourself: the app shows the source. Answer with the reply object."}


def build_knowledge_service():
    """The service when MEDICAL_KB_ENABLED is true and its parts are installed and indexed; None otherwise (the tool is then not offered)."""
    if not settings.MEDICAL_KB_ENABLED:
        return None
    try:
        from app.rag import vector_store
        from app.rag.embedder import E5Embedder
        client = vector_store.open_client(vector_store.chroma_path())
        collection = client.get_collection(medlineplus_store.COLLECTION, embedding_function=None)
        if collection.count() == 0 or (collection.metadata or {}).get("model") != E5Embedder.name:
            logger.warning("medical knowledge is on but the MedlinePlus index is empty or built with another model")
            return None
        return MedicalKnowledge(collection, E5Embedder())
    except Exception as error:   # chromadb / sentence-transformers missing or no index: the agent still works without the tool
        logger.warning("medical knowledge is on but not available: %s", type(error).__name__)
        return None


_cache: dict = {}


def get_knowledge_service():
    """`build_knowledge_service` once (opening Chroma on every chat message would be slow). A failed build is retried on the next call."""
    if not settings.MEDICAL_KB_ENABLED:
        return None
    if "service" not in _cache:
        service = build_knowledge_service()
        if service is None:
            return None
        _cache["service"] = service
    return _cache["service"]


def knowledge_sources(tool_calls) -> list[dict]:
    """Sources the model was shown this turn (id, title, url, source), for phase 5 grounding. Built from tool results, never from model text."""
    out: dict[str, dict] = {}
    for call in tool_calls:
        if call.ok and call.name == "search_medical_knowledge" and isinstance(call.result, dict):
            for match in call.result.get("matches") or []:
                out.setdefault(match["url"], {"title": match["title"], "url": match["url"], "source": match["source"]})
    return list(out.values())
