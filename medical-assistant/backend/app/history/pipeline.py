from __future__ import annotations

import asyncio
import json
from datetime import date

from app.history.retrieve import knowledge_matches, lexical_rank
from app.history.timeline import build_timeline

MODES = ("llm", "rag", "rag_kg")
INSTRUCTION = (
    "You support a doctor. Decide which past events in the patient's history could plausibly be connected to the new complaint. "
    "Use ONLY the events listed (cite their id exactly). Never state a diagnosis: use 'possible link, needs review'. "
    "Return only JSON: {\"links\":[{\"event_id\":\"...\",\"explanation\":\"short note with the medical basis\",\"confidence\":\"possible|unlikely\"}]}. "
    "Return {\"links\":[]} if nothing is plausibly connected.")


def _json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"): text = text.strip("`").removeprefix("json").strip()
    try: return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1]) if start >= 0 and end > start else {}


async def _default_llm(messages, llm_options):
    from app.llm import chat
    return await chat(messages, max_tokens=1200, json_mode=True, **(llm_options or {}))


def _fallback_note(match: dict) -> str:
    when = f"{match['years_since']} years ago" if match["years_since"] is not None else "at an unknown date"
    return f"{match['matched_term'].title()} {when}. {match['basis']} {match['suggest']}"


async def find_relevant_events(records: dict, complaint: str, mode: str = "rag_kg", top_k: int = 8, llm_options: dict | None = None,
                               today: date | None = None, llm=None, timeout: float = 120) -> dict:
    """mode 'llm': the whole timeline goes to the model. 'rag': only the retrieved events. 'rag_kg': retrieved events plus knowledge-graph
    matches and a timing check. Every returned link cites a real timeline event; anything else the model says is dropped."""
    if mode not in MODES: raise ValueError(f"mode must be one of {MODES}")
    today = today or date.today()
    events = build_timeline(records)
    by_id = {e["id"]: e for e in events}
    matches = knowledge_matches(events, complaint, today) if mode == "rag_kg" else []
    if mode == "llm": candidates = events
    else:
        candidates = lexical_rank(events, complaint, top_k)
        for m in matches:
            if m["event_id"] not in {c["id"] for c in candidates}: candidates.append(by_id[m["event_id"]])
    kg_by_event = {}
    for m in matches: kg_by_event.setdefault(m["event_id"], []).append(m)

    links, llm_used, note = [], False, None
    if candidates:
        listing = "\n".join(f"- id={e['id']} | date={e['date'] or 'unknown'} | {e['label']}: {e['text'][:300]}" for e in candidates)
        knowledge = "".join(f"\nKnown: {m['matched_term']} -> {m['effect']} ({m['basis']}) timing={m['timing']} years_since={m['years_since']}" for m in matches)
        user = f"Today: {today.isoformat()}\nNew complaint: {complaint}\nPast events:\n{listing}{knowledge}"
        try:
            reply = await asyncio.wait_for((llm or _default_llm)([{"role": "system", "content": INSTRUCTION}, {"role": "user", "content": user}], llm_options), timeout)
            raw = reply if isinstance(reply, str) else (reply.get("text") or reply.get("content") or "")
            for item in _json(raw).get("links", []):
                event = by_id.get(str(item.get("event_id")))
                if not event or event["id"] not in {c["id"] for c in candidates} or not str(item.get("explanation") or "").strip(): continue   # uncited or invented: dropped
                links.append({"event_id": event["id"], "date": event["date"], "label": event["label"], "explanation": str(item["explanation"]).strip()[:600],
                              "confidence": "unlikely" if item.get("confidence") == "unlikely" else "possible", "evidence": event["text"][:300]})
            llm_used = True
        except Exception:
            note = "The model could not be reached; showing knowledge-table matches only." if mode == "rag_kg" else "The model could not be reached."
    if mode == "rag_kg":
        have = {l["event_id"] for l in links}
        for eid, ms in kg_by_event.items():
            m = next((x for x in ms if x["timing"] != "too_early"), ms[0])
            if m["timing"] == "too_early":
                links = [l for l in links if l["event_id"] != eid]
                continue
            event = by_id[eid]
            if eid in have:
                for l in links:
                    if l["event_id"] == eid: l["basis"] = m["basis"]; l["timing"] = m["timing"]; l["knowledge_id"] = m["knowledge_id"]
            else:
                links.append({"event_id": eid, "date": event["date"], "label": event["label"], "explanation": _fallback_note(m), "confidence": "possible",
                              "evidence": event["text"][:300], "basis": m["basis"], "timing": m["timing"], "knowledge_id": m["knowledge_id"]})
    return {"mode": mode, "complaint": complaint, "links": links, "candidates": [c["id"] for c in candidates], "timeline_size": len(events), "llm_used": llm_used,
            "note": note, "disclaimer": "Decision support for doctors only. These are possible links that need clinical review, not diagnoses."}
