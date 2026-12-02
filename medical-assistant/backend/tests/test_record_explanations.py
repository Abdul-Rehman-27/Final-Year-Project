"""Phase 7: plain-language explanations of the patient's own lab report and prescription (app/record_explanations.py)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

from app import record_explanations as rx_, tools
from app.agent import clean_args
from test_records import call, ctx, run, tool_map, world  # noqa: F401  (world is a fixture)

DISEASE_WORDS = re.compile(r"anemia|anaemia|infection|diabetes|cancer|leukemia|you have|means that you|caused by|because of", re.I)


@pytest.mark.parametrize("row,expected", [
    ({"result": "13.5", "reference": "12-16", "flag": "normal"}, "within"), ({"result": "12.9", "reference": "4-11", "flag": "high"}, "high"),
    ({"result": "3", "reference": "4-11", "flag": "L"}, "low"), ({"result": "5", "reference": "4-11", "flag": "critical"}, "critical"),
    ({"result": "5", "reference": "4-11", "flag": "abnormal"}, "abnormal"),
    ({"result": "10", "reference": "12 - 16"}, "low"), ({"result": "17", "reference": "12–16"}, "high"), ({"result": "14", "reference": "12 to 16"}, "within"),
    ({"result": "6", "reference": "< 5"}, "high"), ({"result": "4", "reference": "<5"}, "within"), ({"result": "2", "reference": ">= 3"}, "low"),
    ({"result": "Positive", "reference": "Negative"}, "none"), ({"result": "7"}, "none"), ({"result": "7", "reference": "see chart"}, "none"),
    ({"result": "7", "reference": "16-12"}, "none"),
])
def test_status_comes_from_the_lab_flag_or_a_clear_numeric_range_never_a_guess(row, expected):
    assert rx_.status_of(row) == expected


def test_lab_explanation_compares_with_the_printed_range_and_says_nothing_else(world):
    out = run(tool_map(world)["explain_my_lab_report"], report_id=1)["shown_to_patient"]
    assert "Hemoglobin: 13.5 g/dL. Within the reference range (12-16)." in out and "WBC: 12.9 x10^9/L. Above the reference range (4-11)." in out
    assert "Repeat in 3 months" in out and "not a diagnosis" in out and "LAB-0001" in out
    assert not DISEASE_WORDS.search(out.split("\n", 1)[1].replace("This is not a diagnosis", "").replace("not by itself mean", ""))


def test_image_only_and_empty_reports_get_the_fixed_lines_not_an_explanation(world):
    from app import records
    assert records.TEXT["english"]["image_only"] in run(tool_map(world)["explain_my_lab_report"], report_id=2)["shown_to_patient"]
    assert records.TEXT["english"]["nothing"] in run(tool_map(world)["explain_my_lab_report"], report_id=3)["shown_to_patient"]


def test_another_patients_or_unready_report_is_an_error_text(world):
    for report_id in (4, 5, 999):
        out = run(tool_map(world)["explain_my_lab_report"], report_id=report_id)
        assert out["shown_to_patient"].startswith("I could not find") and "WBC" not in out["shown_to_patient"]


def test_prescription_is_repeated_exactly_with_no_added_purpose_or_dose(world):
    out = run(tool_map(world)["explain_my_prescription"], prescription_id=1)["shown_to_patient"]
    assert "• Amoxicillin: 500 mg, twice daily." in out and "• Paracetamol: 500 mg, when needed." in out and "For 7 days." in out and "After meals" in out
    assert "ask your doctor or pharmacist" in out and "RX-0001" in out
    assert not re.search(r"antibiotic|painkiller|infection|fever|side effects? (?:are|include)", out, re.I)


def test_another_patients_prescription_is_not_found(world):
    out = run(tool_map(world)["explain_my_prescription"], prescription_id=3)["shown_to_patient"]
    assert out == rx_.TEXT["english"]["unknown_rx"] and "OtherMed" not in out


def test_the_model_cannot_choose_the_patient_and_tools_are_portal_only(world):
    spec = tool_map(world)["explain_my_lab_report"]
    assert clean_args(spec, {"report_id": 1, "patient_id": 55}) == ({"report_id": 1}, 1)
    names = {"explain_my_lab_report", "explain_my_prescription"}
    assert names <= set(tool_map(world, portal_on=True)) and not (names & set(tool_map(world, portal_on=False)))


@pytest.mark.parametrize("language", ["urdu", "roman"])
def test_every_language_has_every_line_and_renders(world, language):
    assert set(rx_.TEXT[language]) == set(rx_.TEXT["english"])
    lab = run(tool_map(world)["explain_my_lab_report"], ctx(language=language), report_id=1)["shown_to_patient"]
    rx = run(tool_map(world)["explain_my_prescription"], ctx(language=language), prescription_id=1)["shown_to_patient"]
    assert "WBC" in lab and "{" not in lab and "Amoxicillin" in rx and "{" not in rx


def test_a_critical_flag_adds_the_contact_your_doctor_line():
    report = {"id": 1, "report_no": "LAB-9", "test_name": "K", "date": "2026-11-20", "kind": "lab", "results": [{"test": "K", "result": "7.1", "unit": "mmol/L", "reference": "3.5-5.0", "flag": "critical"}]}
    out = rx_.lab_explanation(report, "english")
    assert "Marked as critical by the lab (reference: 3.5-5.0)" in out and "contact your doctor today" in out


def test_assembler_shows_the_server_text_not_the_model_text(world):
    reply = tools.assemble_reply({"type": "message", "message": "Your WBC is high so you have an infection."}, [call(world, "explain_my_lab_report", report_id=1)], portal_on=True)
    assert reply["type"] == "message" and "infection" not in reply["message"] and "Above the reference range" in reply["message"]


def test_rules_send_the_model_to_the_explain_tools_and_forbid_interpreting():
    assert "explain_my_lab_report" in tools.AGENT_RULES and "Never explain, interpret or add to a result" in tools.AGENT_RULES
