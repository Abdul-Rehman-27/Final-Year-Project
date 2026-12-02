"""Phase 5: the patient's own records (lab and radiology reports, prescriptions, allergies) through the connector and the tools."""
import asyncio
import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MEDICAL_ASSISTANT_DB", str(Path(tempfile.mkdtemp()) / "test.sqlite3"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from sqlalchemy import event, text

from app import records, tools
from app.agent import AgentContext, ToolCall, clean_args
from app.hospital_connector import HospitalConnector
from test_hospital_connector import NOW, make_portal

PATIENT = 99
CBC_ROWS = json.dumps([{"test": "Hemoglobin", "result": "13.5", "unit": "g/dL", "reference": "12-16", "flag": "normal"},
                       {"test": "WBC", "result": "12.9", "unit": "x10^9/L", "reference": "4-11", "flag": "high"}])


@pytest.fixture
def world(tmp_path):
    url, engine = make_portal(tmp_path)
    with engine.begin() as c:
        for sql in (
            "CREATE TABLE portal_lab_reports (id INTEGER PRIMARY KEY, report_no TEXT, test_name TEXT, kind TEXT, patient_id INTEGER, status TEXT, scheduled_for TIMESTAMP, results TEXT, "
            "findings TEXT, impression TEXT, comments TEXT, reported_by_name TEXT, technique TEXT, performed_at TIMESTAMP, created_at TIMESTAMP)",
            "CREATE TABLE portal_lab_report_files (id INTEGER PRIMARY KEY, report_id INTEGER, name TEXT, content_type TEXT, size INTEGER, data BLOB)",
            "CREATE TABLE portal_prescriptions (id INTEGER PRIMARY KEY, rx_no TEXT, patient_id INTEGER, doctor_id INTEGER, issued_on DATE, duration_days INTEGER, status TEXT, instructions TEXT)",
            "CREATE TABLE portal_prescription_items (id INTEGER PRIMARY KEY, prescription_id INTEGER, position INTEGER, medicine TEXT, dosage TEXT, timing TEXT)",
            "CREATE TABLE portal_patient_allergies (id INTEGER PRIMARY KEY, patient_id INTEGER, substance TEXT, reaction TEXT, severity TEXT, note TEXT, deleted_at TIMESTAMP, deletion_reason TEXT)",
            "CREATE TABLE portal_patient_allergy_status (patient_id INTEGER PRIMARY KEY, no_known_allergies BOOLEAN, confirmed_by_doctor_id INTEGER, confirmed_at TIMESTAMP)",
            "CREATE TABLE portal_patient_allergy_history (id INTEGER PRIMARY KEY, patient_id INTEGER, details TEXT)",
        ):
            c.execute(text(sql))
        # (id, no, name, kind, patient, status, scheduled, results, findings, impression, comments, reported_by, technique, performed, created)
        reports = [
            (1, "LAB-0001", "CBC", "lab", 99, "ready", None, CBC_ROWS, "", "", "Repeat in 3 months", "Dr. Lab", "", "2026-11-20 04:00:00", "2026-11-19 04:00:00"),
            (2, "RAD-0002", "Chest X-ray", "radiology", 99, "ready", None, "[]", "", "", "", "Dr. Omar", "", "2026-11-24 03:40:00", "2026-11-24 03:00:00"),   # image only
            (3, "RAD-0003", "Knee X-ray", "radiology", 99, "ready", None, "[]", "", "", "", "Dr. Omar", "", "2026-11-22 03:40:00", "2026-11-22 03:00:00"),     # nothing
            (4, "LAB-0004", "Lipid profile", "lab", 99, "requested", None, CBC_ROWS, "x", "x", "x", None, "", None, "2026-11-25 03:00:00"),                   # not ready
            (5, "LAB-0005", "Other patient CBC", "lab", 55, "ready", None, CBC_ROWS, "", "", "", None, "", "2026-11-20 04:00:00", "2026-11-19 04:00:00"),     # someone else's
            (6, "RAD-0006", "Abdomen ultrasound", "radiology", 99, "ready", None, "[]", "Liver normal in size.", "No acute findings.", "", "Dr. Omar", "", "2026-11-23 03:40:00", "2026-11-23 03:00:00"),
            (7, "LAB-0007", "Urine report", "lab", 99, "ready", None, "[]", "", "", "", None, "", "2026-11-21 04:00:00", "2026-11-21 03:00:00"),             # PDF only, lab
        ]
        for row in reports:
            c.execute(text("INSERT INTO portal_lab_reports VALUES (:a,:b,:c,:d,:e,:f,:g,:h,:i,:j,:k,:l,:m,:n,:o)"), dict(zip("abcdefghijklmno", row)))
        for fid, rid, kind in ((1, 2, "image/png"), (2, 6, "image/jpeg"), (3, 7, "application/pdf"), (4, 3, "application/pdf")):
            c.execute(text("INSERT INTO portal_lab_report_files VALUES (:i, :r, 'f', :k, 4, :d)"), {"i": fid, "r": rid, "k": kind, "d": b"SECRET-BYTES"})
        c.execute(text("INSERT INTO portal_prescriptions VALUES (1, 'RX-0001', 99, 10, '2026-11-25', 7, 'active', 'After meals')"))
        c.execute(text("INSERT INTO portal_prescriptions VALUES (2, 'RX-0002', 99, 10, '2026-11-01', 5, 'active', '')"))          # duration passed -> completed
        c.execute(text("INSERT INTO portal_prescriptions VALUES (3, 'RX-0003', 55, 10, '2026-11-25', 7, 'active', '')"))          # someone else's
        for row in ((1, 1, 1, "Amoxicillin", "500 mg", "twice daily"), (2, 1, 2, "Paracetamol", "500 mg", "when needed"), (3, 2, 1, "Ibuprofen", "200 mg", "daily"), (4, 3, 1, "OtherMed", "1 mg", "daily")):
            c.execute(text("INSERT INTO portal_prescription_items VALUES (:a,:b,:c,:d,:e,:f)"), dict(zip("abcdef", row)))
        c.execute(text("INSERT INTO portal_patient_allergies VALUES (1, 99, 'Penicillin', 'Rash', 'severe', 'private note', NULL, NULL)"))
        c.execute(text("INSERT INTO portal_patient_allergies VALUES (2, 99, 'Peanuts', 'Hives', 'mild', '', '2026-11-26 05:00:00', 'entered by mistake')"))   # soft deleted
        c.execute(text("INSERT INTO portal_patient_allergy_status VALUES (98, 1, 10, '2026-11-20 05:00:00')"))
        c.execute(text("INSERT INTO portal_patient_allergy_history VALUES (1, 99, 'HISTORY-SECRET')"))
    connector = HospitalConnector(url, now=lambda: NOW)
    return {"connector": connector, "engine": engine, "url": url, "tmp": tmp_path}


def ctx(patient=PATIENT, language="english"):
    return AgentContext(patient_id=str(patient), conversation_id="c1", language=language)


def tool_map(world, portal_on=True):
    return {t.name: t for t in tools.build_tools(connector=world["connector"], portal_on=portal_on)}


def run(tool, context=None, **args):
    return asyncio.run(tool.run(context or ctx(), **args))


# ---------------------------------------------------------------- connector
def test_lab_reports_are_ready_own_and_newest_first(world):
    got = world["connector"].lab_reports(PATIENT)
    assert [r["id"] for r in got] == [2, 6, 3, 7, 1]            # 4 is not ready, 5 belongs to someone else
    assert all("data" not in r for r in got)


def test_has_image_only_for_radiology_with_an_image_file(world):
    flags = {r["id"]: r["has_image"] for r in world["connector"].lab_reports(PATIENT)}
    assert flags == {1: False, 2: True, 3: False, 6: True, 7: False}      # 3: PDF only radiology, 7: PDF on a lab report


def test_one_report_other_patient_or_not_ready_is_none(world):
    c = world["connector"]
    assert c.lab_report(PATIENT, 5) is None and c.lab_report(PATIENT, 4) is None and c.lab_report(PATIENT, 999) is None
    assert c.lab_report(55, 1) is None
    report = c.lab_report(PATIENT, 1)
    assert report["report_no"] == "LAB-0001" and report["results"][0]["test"] == "Hemoglobin" and report["comments"] == "Repeat in 3 months"


def test_file_bytes_are_never_selected_and_history_is_never_read(world):
    seen = []
    c = world["connector"]
    c.lab_reports(PATIENT)          # creates the engine
    event.listen(c._engine, "before_cursor_execute", lambda conn, cur, statement, *a: seen.append(statement))
    c.lab_reports(PATIENT); c.lab_report(PATIENT, 2); c.prescriptions(PATIENT); c.allergies(PATIENT)
    joined = "\n".join(seen).lower()
    assert seen and not re.search(r"\bf\.data\b|\bselect\s+data\b", joined)
    assert "deletion_reason" not in joined and "allergy_history" not in joined


def test_prescriptions_own_with_effective_status_and_items(world):
    got = world["connector"].prescriptions(PATIENT)
    assert [(r["rx_no"], r["status"]) for r in got] == [("RX-0001", "active"), ("RX-0002", "completed")]
    assert [i["medicine"] for i in got[0]["items"]] == ["Amoxicillin", "Paracetamol"] and got[0]["doctor_name"] == "Dr. Sana Malik"
    assert [r["rx_no"] for r in world["connector"].prescriptions(PATIENT, active_only=True)] == ["RX-0001"]
    assert all(r["rx_no"] != "RX-0003" for r in got)


def test_allergies_current_rows_only_and_no_deletion_reason(world):
    data = world["connector"].allergies(PATIENT)
    assert [i["substance"] for i in data["items"]] == ["Penicillin"]          # Peanuts is soft deleted
    assert set(data["items"][0]) == {"id", "substance", "reaction", "severity", "note"} and not data["no_known_allergies"]
    assert "mistake" not in json.dumps(data) and "HISTORY-SECRET" not in json.dumps(data)


def test_allergies_no_known_confirmed_by_a_doctor_and_not_recorded(world):
    none = world["connector"].allergies(98)
    assert none["items"] == [] and none["no_known_allergies"] and none["confirmed_by_name"] == "Dr. Sana Malik" and none["confirmed_at"] == "2026-11-20"
    unrecorded = world["connector"].allergies(97)
    assert unrecorded["items"] == [] and not unrecorded["no_known_allergies"]


def test_a_database_without_the_allergy_tables_reports_nothing_recorded(tmp_path):
    url, _ = make_portal(tmp_path)          # no allergy tables here
    data = HospitalConnector(url, now=lambda: NOW).allergies(PATIENT)
    assert data["items"] == [] and not data["no_known_allergies"]


# ---------------------------------------------------------------- lab rules (in the tool, not the model)
def test_rule_text_shows_the_stored_text_with_the_report_number(world):
    out = run(tool_map(world)["get_lab_report"], report_id=1)
    assert out["rule"] == "text" and out["report_no"] == "LAB-0001"
    shown = out["shown_to_patient"]
    assert "LAB-0001" in shown and "Hemoglobin: 13.5 g/dL (reference: 12-16)" in shown and "WBC: 12.9 x10^9/L (reference: 4-11) [high]" in shown and "Repeat in 3 months" in shown
    assert out["card"]["has_image"] is False


def test_rule_text_with_an_image_still_offers_the_button(world):
    out = run(tool_map(world)["get_lab_report"], report_id=6)
    assert out["rule"] == "text" and "Liver normal in size." in out["shown_to_patient"] and out["card"]["has_image"] is True


@pytest.mark.parametrize("language", ["english", "urdu", "roman"])
def test_rule_image_only_gives_the_fixed_line_and_never_describes_the_image(world, language):
    out = run(tool_map(world)["get_lab_report"], ctx(language=language), report_id=2)
    assert out["rule"] == "image_only" and out["has_image"] is True
    assert records.TEXT[language]["image_only"] in out["shown_to_patient"] and "RAD-0002" in out["shown_to_patient"]
    assert out["card"]["view_image_label"] == records.TEXT[language]["view_image"]
    assert "SECRET-BYTES" not in json.dumps(out)


def test_rule_nothing_when_there_is_neither_text_nor_an_image(world):
    for report_id in (3, 7):          # radiology with a PDF only, lab with a PDF only
        out = run(tool_map(world)["get_lab_report"], report_id=report_id)
        assert out["rule"] == "nothing" and records.TEXT["english"]["nothing"] in out["shown_to_patient"] and out["card"]["has_image"] is False


def test_the_rules_match_the_doctor_page_definition_of_text():
    assert records.lab_rule({"results": [{"test": "", "result": "  "}], "findings": " ", "has_image": False}) == "nothing"
    assert records.lab_rule({"results": [], "technique": "PA view", "has_image": True}) == "image_only"      # technique alone is not text
    assert records.lab_rule({"results": [{"result": "5"}], "has_image": True}) == "text"


def test_unknown_or_foreign_report_is_an_error_not_a_card(world):
    spec = tool_map(world)["get_lab_report"]
    assert run(spec, report_id=5)["error"] == "unknown_report" and run(spec, report_id=4)["error"] == "unknown_report" and run(spec, report_id=999)["error"] == "unknown_report"
    assert "card" not in run(spec, report_id=5) and "LAB-0005" not in json.dumps(run(spec, report_id=5))


def test_list_names_every_ready_report_with_its_number(world):
    out = run(tool_map(world)["list_my_lab_reports"])
    assert [r["report_no"] for r in out["reports"]] == ["RAD-0002", "RAD-0006", "RAD-0003", "LAB-0007", "LAB-0001"]
    assert all(number in out["shown_to_patient"] for number in ("RAD-0002", "LAB-0001")) and "LAB-0004" not in out["shown_to_patient"] and "LAB-0005" not in out["shown_to_patient"]


# ---------------------------------------------------------------- prescriptions and allergies wording
def test_prescriptions_cite_the_number_and_repeat_stored_text_exactly(world):
    out = run(tool_map(world)["list_my_prescriptions"])
    shown = out["shown_to_patient"]
    assert "RX-0001" in shown and "RX-0002" in shown and "RX-0003" not in shown and "OtherMed" not in shown
    assert "• Amoxicillin — 500 mg, twice daily" in shown and "After meals" in shown and "(active)" in shown and "(completed)" in shown


def test_allergies_rows_none_confirmed_and_not_recorded_wording(world):
    spec = tool_map(world)["list_my_allergies"]
    rows = run(spec)
    assert rows["state"] == "rows" and "Penicillin" in rows["shown_to_patient"] and "severe" in rows["shown_to_patient"] and "Peanuts" not in rows["shown_to_patient"]
    assert "private note" not in rows["shown_to_patient"] and "mistake" not in rows["shown_to_patient"]
    none = run(spec, ctx(98))
    assert none["state"] == "none_confirmed" and none["shown_to_patient"] == "No known allergies, recorded by Dr. Sana Malik on 2026-11-20."
    unrecorded = run(spec, ctx(97))
    assert unrecorded["state"] == "not_recorded" and "No allergies are recorded" in unrecorded["shown_to_patient"]
    for language in ("english", "urdu", "roman"):       # never an unqualified "you have no allergies"
        for patient in (97, 98):
            assert "you have no allergies" not in run(spec, ctx(patient, language))["shown_to_patient"].lower()


# ---------------------------------------------------------------- who is the patient, and where the tools exist
def test_the_model_cannot_choose_the_patient(world):
    spec = tool_map(world)["list_my_prescriptions"]
    assert clean_args(spec, {"patient_id": "55"}) == ({}, 1)
    assert "RX-0003" not in run(spec)["shown_to_patient"]
    lab = tool_map(world)["get_lab_report"]
    assert clean_args(lab, {"report_id": 1, "patient_id": 55}) == ({"report_id": 1}, 1)


def test_record_tools_exist_only_in_portal_mode(world):
    names = {"list_my_lab_reports", "get_lab_report", "list_my_prescriptions", "list_my_allergies"}
    assert names <= set(tool_map(world, portal_on=True)) and not (names & set(tool_map(world, portal_on=False)))
    assert not (names & {t.name for t in tools.build_tools(connector=None, portal_on=True, local_doctors=None)})


def test_non_numeric_patient_id_gets_nothing(world):
    out = run(tool_map(world)["list_my_allergies"], ctx("abc"))
    assert out == {"error": "not_available"}


# ---------------------------------------------------------------- reply assembly: the text comes from the database, not the model
def call(world, name, **args):
    return ToolCall(name, True, run(tool_map(world)[name], **args))


def test_assembler_builds_a_lab_report_card_and_overrides_model_text(world):
    calls = [call(world, "list_my_lab_reports"), call(world, "get_lab_report", report_id=2)]
    reply = tools.assemble_reply({"type": "message", "message": "Your X-ray shows a fracture, haemoglobin 5.0, call 021-123-4567"}, calls, portal_on=True)
    assert reply["type"] == "lab_report" and reply["report"]["report_id"] == 2 and reply["report"]["has_image"] is True
    assert "fracture" not in reply["message"] and "RAD-0002" in reply["message"] and records.TEXT["english"]["image_only"] in reply["message"]


def test_assembler_uses_a_message_for_lists_and_dedupes_repeated_calls(world):
    calls = [call(world, "list_my_allergies"), call(world, "list_my_allergies"), call(world, "list_my_prescriptions")]
    reply = tools.assemble_reply({"type": "message", "message": "You have no allergies."}, calls, portal_on=True)
    assert reply["type"] == "message" and "no allergies" not in reply["message"].lower() and reply["message"].count("Penicillin") == 1 and "RX-0001" in reply["message"]


def test_assembler_leaves_medical_and_emergency_replies_alone_and_ignores_failed_tools(world):
    calls = [call(world, "list_my_allergies")]
    medical = {"type": "medical", "emergency": {"level": "none"}, "condition": "headache"}
    assert tools.assemble_reply(medical, calls, portal_on=True) == medical
    emergency = {"type": "medical", "emergency": {"level": "emergency"}}
    assert tools.assemble_reply(emergency, calls, portal_on=True) == emergency
    failed = [ToolCall("get_lab_report", True, {"error": "unknown_report"}), ToolCall("list_my_allergies", False)]
    assert tools.assemble_reply({"type": "message", "message": "Not available."}, failed, portal_on=True) == {"type": "message", "message": "Not available."}


def test_record_answers_are_not_flagged_as_invented_facts(world):
    reply = {"type": "message", "message": "Here is your report from 21 Nov, 10:30."}
    assert not tools.ungrounded_facts(reply, [call(world, "get_lab_report", report_id=1)])
    assert tools.ungrounded_facts(reply, [])


def test_rules_tell_the_model_not_to_write_or_describe_records():
    rules = tools.AGENT_RULES
    assert "list_my_lab_reports" in rules and "Never describe, read or interpret a report image" in rules and "Never tell the patient they have no allergies" in rules
    assert "Do not give medicine doses" in rules


# ---------------------------------------------------------------- booked / pending tests (portal "Lab reports" page shows them; the chat said "no reports")
def test_lab_bookings_are_own_pending_only_and_carry_no_result_text(world):
    rows = world["connector"].lab_bookings(PATIENT)
    assert [r["test_name"] for r in rows] == ["Lipid profile"]           # id 4 is 'requested'; ready reports and other patients' tests are not listed
    assert set(rows[0]) == {"id", "report_no", "test_name", "kind", "status", "date", "time", "requested_on"}
    assert world["connector"].lab_bookings(12345) == []


def test_list_my_lab_bookings_tool_shows_server_text_in_each_language(world):
    out = run(tool_map(world)["list_my_lab_bookings"])
    assert "Lipid profile" in out["shown_to_patient"] and "awaiting scheduling" in out["shown_to_patient"]
    assert "list_my_lab_bookings" in tools.RECORD_TOOLS and "list_my_lab_bookings" not in tool_map(world, portal_on=False)
    for language in ("english", "urdu", "roman"):
        assert records.lab_bookings_text([], language) and records.lab_bookings_text(world["connector"].lab_bookings(PATIENT), language)
