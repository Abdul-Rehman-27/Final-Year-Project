import asyncio
import json
from datetime import date

from app.history.pipeline import find_relevant_events
from app.history.retrieve import knowledge_matches
from app.history.timeline import build_timeline

RECORDS = {"appointments": [{"id": 1, "starts_at": "2025-01-10", "reason": "Skin rash", "status": "done"}],
           "prescriptions": [{"id": 5, "issued_on": "2018-03-02", "medicine": "Doxorubicin", "dosage": "60 mg/m2", "timing": "", "instructions": "chemotherapy cycle"},
                             {"id": 6, "issued_on": "2025-06-01", "medicine": "Paracetamol", "dosage": "500mg", "timing": "", "instructions": ""}],
           "reports": [], "patient_records": [{"created_at": "2018-02-01", "category": "history", "content": "Breast cancer treated", "metadata": {}}], "allergies": []}
TODAY = date(2026, 12, 1)


def run(mode, llm=None):
    return asyncio.run(find_relevant_events(RECORDS, "chest pain and breathlessness", mode, today=TODAY, llm=llm))


def test_timeline_dated_and_ordered():
    events = build_timeline(RECORDS)
    assert events[0]["id"] == "note:0" and events[1]["id"] == "rx:5:Doxorubicin" and all(e["date"] for e in events)


def test_knowledge_match_has_timing():
    m = knowledge_matches(build_timeline(RECORDS), "chest pain", TODAY)
    assert [x["knowledge_id"] for x in m] == ["anthracycline_cardiotoxicity"] and m[0]["timing"] == "plausible" and 8 < m[0]["years_since"] < 9


def test_rag_kg_works_without_model_and_cites_record():
    async def down(messages, options): raise RuntimeError("offline")
    out = run("rag_kg", down)
    assert out["llm_used"] is False and out["links"][0]["event_id"] == "rx:5:Doxorubicin" and "echocardiography" in out["links"][0]["explanation"]


def test_invented_event_ids_are_dropped():
    async def fake(messages, options): return json.dumps({"links": [{"event_id": "rx:999", "explanation": "made up"}, {"event_id": "rx:5:Doxorubicin", "explanation": "Cardiotoxic drug.", "confidence": "possible"}]})
    out = run("llm", fake)
    assert [l["event_id"] for l in out["links"]] == ["rx:5:Doxorubicin"]


def test_modes_validated():
    try: run("bogus"); raise AssertionError
    except ValueError: pass


def test_plain_rag_misses_what_knowledge_graph_finds():
    async def none(messages, options): return json.dumps({"links": []})
    assert run("rag", none)["candidates"] == [] and run("rag_kg", none)["links"][0]["event_id"] == "rx:5:Doxorubicin"
