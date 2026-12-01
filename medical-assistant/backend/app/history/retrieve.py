from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date

from app.history.knowledge import KNOWLEDGE

_STOP = {"a", "an", "the", "i", "have", "has", "with", "and", "or", "of", "in", "on", "for", "to", "is", "are", "my", "me", "since", "days", "day", "now", "very"}


def words(text: str) -> list[str]:
    return [w[:6] if len(w) > 6 else w for w in re.findall(r"\w+", (text or "").lower()) if w not in _STOP and len(w) > 1]


def years_between(event_date: str | None, today: date) -> float | None:
    try: return (today - date.fromisoformat(event_date)).days / 365.25 if event_date else None
    except ValueError: return None


def lexical_rank(events: list[dict], complaint: str, top_k: int) -> list[dict]:
    """BM25-style ranking of timeline events against the complaint (the retrieval step: ranking over the patient's history)."""
    q = words(complaint)
    docs = [Counter(words(f"{e['label']} {e['text']}")) for e in events]
    n, avg = len(docs) or 1, (sum(sum(d.values()) for d in docs) / max(len(docs), 1)) or 1
    scored = []
    for e, d in zip(events, docs):
        length = sum(d.values()) or 1
        score = 0.0
        for term in set(q):
            tf = d.get(term, 0)
            if tf:
                df = sum(1 for x in docs if term in x)
                score += math.log(1 + (n - df + 0.5) / (df + 0.5)) * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / avg))
        scored.append({**e, "score": round(score, 4)})
    return [e for e in sorted(scored, key=lambda e: -e["score"]) if e["score"] > 0][:top_k]


def knowledge_matches(events: list[dict], complaint: str, today: date | None = None) -> list[dict]:
    """Knowledge-graph step: complaint symptom -> known late effects -> past treatment events, with an explicit timing check."""
    today = today or date.today()
    text = (complaint or "").lower()
    found = []
    for entry in KNOWLEDGE:
        if not any(s in text for s in entry["symptoms"]): continue
        for e in events:
            hay = f"{e['label']} {e['text']}".lower()
            term = next((t for t in entry["treatment"] if t in hay), None)
            if not term: continue
            gap = years_between(e["date"], today)
            if gap is None: timing = "unknown"
            elif gap < entry["min_years"]: timing = "too_early"
            elif gap > entry["max_years"]: timing = "late"
            else: timing = "plausible"
            found.append({"event_id": e["id"], "knowledge_id": entry["id"], "matched_term": term, "effect": entry["effect"], "basis": entry["basis"],
                          "suggest": entry["suggest"], "years_since": None if gap is None else round(gap, 1), "timing": timing})
    return found
