import asyncio

from app.history.overview import FORMATS, summarize_history

RECORDS = {"appointments": [], "prescriptions": [{"id": 1, "issued_on": "2024-01-01", "medicine": "Metformin", "dosage": "500mg", "timing": "", "instructions": ""}],
           "reports": [], "patient_records": [], "allergies": []}


def test_prompt_has_format_diagnoses_and_records():
    seen = {}
    async def fake(messages, options): seen["user"] = messages[1]["content"]; return "- Type 2 diabetes - Metformin - active"
    out = asyncio.run(summarize_history(RECORDS, [{"name": "Type 2 diabetes", "status": "active"}], "problem_based", fake))
    assert out["format"] == "problem_based" and "Type 2 diabetes (status: active" in seen["user"] and "Metformin" in seen["user"] and FORMATS["problem_based"] in seen["user"]


def test_bad_format_and_empty_inputs_rejected():
    async def fake(messages, options): return "x"
    for args in ((RECORDS, [], "bogus"), ({}, [], "narrative")):
        try: asyncio.run(summarize_history(*args, fake)); raise AssertionError
        except ValueError: pass
