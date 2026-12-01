from __future__ import annotations

import json
from datetime import date, datetime


def _day(value) -> date | None:
    if isinstance(value, datetime): return value.date()
    if isinstance(value, date): return value
    if isinstance(value, str) and value[:10].count("-") == 2:
        try: return date.fromisoformat(value[:10])
        except ValueError: return None
    return None


def _text(*parts) -> str:
    out = []
    for part in parts:
        if part in (None, "", [], {}): continue
        out.append(json.dumps(part, default=str) if isinstance(part, (dict, list)) else str(part).strip())
    return "; ".join(p for p in out if p)


def build_timeline(records: dict) -> list[dict]:
    """One dated, id-tagged event list from the patient's whole record (structured rows and free-text notes). Oldest first; undated last."""
    events = []
    add = lambda eid, kind, when, label, text: events.append({"id": eid, "type": kind, "date": (_day(when).isoformat() if _day(when) else None), "label": label, "text": text})
    for a in records.get("appointments", []):
        add(f"appt:{a.get('id')}", "appointment", a.get("starts_at"), "Appointment", _text(a.get("reason"), a.get("status")))
    for p in records.get("prescriptions", []):
        add(f"rx:{p.get('id')}:{p.get('medicine')}", "medication", p.get("issued_on"), str(p.get("medicine") or "Medication"), _text(p.get("medicine"), p.get("dosage"), p.get("timing"), p.get("instructions")))
    for r in records.get("reports", []):
        add(f"report:{r.get('id')}", "lab_report", r.get("scheduled_for"), str(r.get("test_name") or "Report"), _text(r.get("test_name"), r.get("kind"), r.get("results"), r.get("findings"), r.get("impression")))
    for i, n in enumerate(records.get("patient_records", [])):
        add(f"note:{i}", "note", n.get("created_at"), str(n.get("category") or "Note"), _text(n.get("content"), n.get("metadata")))
    for a in records.get("allergies", []):
        add(f"allergy:{a.get('substance')}", "allergy", None, f"Allergy: {a.get('substance')}", _text(a.get("substance"), a.get("reaction"), a.get("severity"), a.get("note")))
    events = [e for e in events if e["text"]]
    return sorted(events, key=lambda e: (e["date"] is None, e["date"] or ""))
