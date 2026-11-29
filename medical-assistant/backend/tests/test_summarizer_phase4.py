"""Phase 4: allergy section in the Markdown, no stored file text, and the summary deadline."""
import asyncio
import time

import pytest

from app.core import settings
from app.summarizer import pipeline
from app.summarizer.markdown import records_to_markdown
from app.summarizer.pipeline import SummaryTimeout, summarize_records

PATIENT = {"full_name": "Test Patient", "age": 30, "gender": "female"}


def test_allergy_rows_section_before_other_records():
    md, sources, _ = records_to_markdown({"patient": PATIENT, "allergies": [{"substance": "Penicillin", "reaction": "rash", "severity": "moderate", "note": ""}],
                                          "prescriptions": [{"medicine": "X", "dosage": "1", "timing": "daily"}]})
    assert "## Allergies" in md and "Penicillin" in md
    assert md.index("## Allergies") < md.index("## Prescriptions")
    assert "CityHospital allergy record" in sources


def test_no_known_allergies_wording_only_when_confirmed():
    md, _, _ = records_to_markdown({"patient": PATIENT, "allergies": [], "allergy_status": {"no_known_allergies": True}})
    assert "No known allergies confirmed by a doctor" in md
    md2, _, _ = records_to_markdown({"patient": PATIENT, "allergies": [], "allergy_status": {}})
    assert "Allergies" not in md2          # nothing recorded -> summary says "Not documented", never "no allergies"


def test_rows_win_over_status_text():
    md, _, _ = records_to_markdown({"patient": PATIENT, "allergies": [{"substance": "Latex"}], "allergy_status": {"no_known_allergies": True}})
    assert "Latex" in md and "No known allergies" not in md


def test_report_number_is_in_the_reports_table():
    md, _, _ = records_to_markdown({"patient": PATIENT, "reports": [{"report_no": "LAB-1001", "test_name": "CBC", "findings": "Normal", "status": "ready"}]})
    assert "report_no" in md and "LAB-1001" in md


def test_stored_report_files_never_become_text():
    md, _, warnings = records_to_markdown({"patient": PATIENT, "files": [{"name": "scan.txt", "content_type": "text/plain", "data": b"SECRET FILE TEXT"}]})
    assert "SECRET FILE TEXT" not in md and warnings == []


def test_user_uploaded_documents_still_work():
    md, _, _ = records_to_markdown({"documents": [{"name": "note.txt", "content_type": "text/plain", "data": b"hello upload"}]})
    assert "hello upload" in md


# ---- deadline -------------------------------------------------------------------------------------------------------
GOOD = '{"patient_overview":"a","chief_complaint":"b","medical_history":"c","surgical_history":"d","medications":"e","allergies":"f","family_history":"g","social_history":"h","vitals_and_results":"i","assessment_and_plan":"j"}'
RECORDS = {"patient": PATIENT}


def run(coro):
    return asyncio.run(coro)


def test_slow_model_stops_at_the_deadline_and_raises_summary_timeout(monkeypatch):
    async def slow_chat(*a, **k):
        await asyncio.sleep(30)
    monkeypatch.setattr(pipeline, "chat", slow_chat)
    monkeypatch.setattr(pipeline, "MIN_USEFUL_SECONDS", 0)
    started = time.monotonic()
    with pytest.raises(SummaryTimeout):
        run(summarize_records(RECORDS, deadline_seconds=0.3))
    assert time.monotonic() - started < 3


def test_no_call_is_started_when_less_than_the_minimum_time_is_left(monkeypatch):
    calls = []
    async def chat(*a, **k):
        calls.append(1); return {"text": GOOD}
    monkeypatch.setattr(pipeline, "chat", chat)
    with pytest.raises(SummaryTimeout):
        run(summarize_records(RECORDS, deadline_seconds=5))        # 5 s left < MIN_USEFUL_SECONDS (10)
    assert calls == []


def test_a_call_is_capped_by_the_time_left(monkeypatch):
    seen = {}
    real = asyncio.wait_for
    async def spy(coro, timeout):
        seen["timeout"] = timeout
        return await real(coro, timeout)
    async def chat(*a, **k):
        return {"text": GOOD}
    monkeypatch.setattr(pipeline, "chat", chat)
    monkeypatch.setattr(pipeline.asyncio, "wait_for", spy)
    run(summarize_records(RECORDS, deadline_seconds=40))
    assert seen["timeout"] <= 40 and seen["timeout"] <= pipeline.CALL_LIMIT_SECONDS


def test_normal_summary_still_works(monkeypatch):
    async def chat(*a, **k):
        return {"text": GOOD, "provider": "t", "model": "m"}
    monkeypatch.setattr(pipeline, "chat", chat)
    out = run(summarize_records(RECORDS, deadline_seconds=60))
    assert out["fields"]["allergies"] == "f"


def test_chunked_path_shares_one_deadline(monkeypatch):
    monkeypatch.setattr(settings, "SUMMARIZER_MAX_CONTEXT_CHARS", 50)
    clock = {"calls": 0}
    async def chat(*a, **k):
        clock["calls"] += 1
        await asyncio.sleep(0.2)
        return {"text": GOOD}
    monkeypatch.setattr(pipeline, "chat", chat)
    monkeypatch.setattr(pipeline, "MIN_USEFUL_SECONDS", 0)
    recs = {"patient": PATIENT, "prescriptions": [{"medicine": "M" * 40, "dosage": "1", "timing": "d"} for _ in range(6)]}
    with pytest.raises(SummaryTimeout):
        run(summarize_records(recs, deadline_seconds=0.5))
    assert clock["calls"] < 4            # stopped part-way, did not run every chunk


def test_no_timeout_true_is_never_used_in_the_summary_path():
    import inspect
    assert "no_timeout" not in inspect.getsource(pipeline)


def test_deadline_setting_bounds_and_old_setting_removed():
    from app.core import Settings
    assert Settings().SUMMARIZER_DEADLINE_SECONDS == 270 < 300
    assert not hasattr(Settings(), "SUMMARIZER_REQUEST_TIMEOUT")
    for bad in (0, 10, 5000):
        with pytest.raises(Exception):
            Settings(SUMMARIZER_DEADLINE_SECONDS=bad)
