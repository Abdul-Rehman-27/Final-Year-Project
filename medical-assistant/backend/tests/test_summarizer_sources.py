"""Phase 4: the summary reads the patient's WHOLE record (no doctor or appointment filter), with report numbers and
current allergies, and never reads stored file bytes, allergy history or deletion reasons."""
import tempfile
from pathlib import Path

from sqlalchemy import create_engine, text

from app.summarizer.sources import CityHospitalSource


def _database(allergy_tables=True, files_table=True) -> str:
    path = Path(tempfile.mkdtemp()) / "hospital.db"
    url = f"sqlite:///{path}"
    engine = create_engine(url)
    ddls = [
        "CREATE TABLE users (id INTEGER, full_name TEXT, date_of_birth DATE, gender TEXT)",
        "CREATE TABLE portal_appointments (id INTEGER, patient_id INTEGER, doctor_id INTEGER, starts_at TEXT, status TEXT, reason TEXT)",
        "CREATE TABLE portal_prescriptions (id INTEGER, patient_id INTEGER, doctor_id INTEGER, issued_on TEXT, status TEXT, instructions TEXT)",
        "CREATE TABLE portal_prescription_items (id INTEGER, prescription_id INTEGER, medicine TEXT, dosage TEXT, timing TEXT, position INTEGER)",
        "CREATE TABLE portal_lab_reports (id INTEGER, report_no TEXT, patient_id INTEGER, requested_by_doctor_id INTEGER, test_name TEXT, kind TEXT, scheduled_for TEXT, results TEXT, findings TEXT, impression TEXT, status TEXT)",
        "INSERT INTO users VALUES (7, 'Test Patient', '1990-01-01', 'female')",
        "INSERT INTO portal_appointments VALUES (1, 7, 3, '2026-11-01', 'completed', 'cough')",
        "INSERT INTO portal_appointments VALUES (2, 7, 9, '2026-11-05', 'completed', 'rash')",
        "INSERT INTO portal_prescriptions VALUES (1, 7, 3, '2026-11-01', 'active', 'after meals')",
        "INSERT INTO portal_prescriptions VALUES (2, 7, 9, '2026-11-02', 'active', 'other doctor')",
        "INSERT INTO portal_prescription_items VALUES (1, 1, 'Paracetamol', '500mg', 'twice daily', 1)",
        "INSERT INTO portal_prescription_items VALUES (2, 2, 'Ibuprofen', '200mg', 'daily', 1)",
        "INSERT INTO portal_lab_reports VALUES (1, 'LAB-1001', 7, 3, 'CBC', 'lab', '2026-11-01', '[]', 'Normal', '', 'ready')",
        "INSERT INTO portal_lab_reports VALUES (2, 'RAD-1002', 7, 9, 'Chest X-ray', 'radiology', '2026-11-03', '[]', 'Clear', '', 'ready')",
        "INSERT INTO portal_lab_reports VALUES (3, 'LAB-1003', 7, 9, 'Lipids', 'lab', '2026-11-04', '[]', '', '', 'requested')",
    ]
    if files_table:
        ddls.append("CREATE TABLE portal_lab_report_files (id INTEGER, report_id INTEGER, name TEXT, content_type TEXT, data BLOB)")
        ddls.append("INSERT INTO portal_lab_report_files VALUES (1, 2, 'PA view', 'image/png', X'89504E47')")
    if allergy_tables:
        ddls += [
            "CREATE TABLE portal_patient_allergies (id INTEGER, patient_id INTEGER, substance TEXT, reaction TEXT, severity TEXT, note TEXT, deleted_at TEXT, deletion_reason TEXT)",
            "CREATE TABLE portal_patient_allergy_status (patient_id INTEGER, no_known_allergies BOOLEAN, confirmed_by_doctor_id INTEGER, confirmed_at TEXT)",
            "CREATE TABLE portal_patient_allergy_history (id INTEGER, patient_id INTEGER, action TEXT, reason TEXT)",
            "INSERT INTO portal_patient_allergies VALUES (1, 7, 'Penicillin', 'rash', 'moderate', '', NULL, NULL)",
            "INSERT INTO portal_patient_allergies VALUES (2, 7, 'Peanuts', 'hives', 'severe', '', '2026-11-06', 'entered by mistake')",
            "INSERT INTO portal_patient_allergy_history VALUES (1, 7, 'deleted', 'entered by mistake')",
        ]
    engine_ctx = engine.begin()
    with engine_ctx as c:
        for ddl in ddls:
            c.execute(text(ddl))
    return url


def test_doctor_id_no_longer_filters_prescriptions_reports_or_appointments():
    records = CityHospitalSource(_database()).records("7", "3")
    assert records["patient"]["full_name"] == "Test Patient"
    assert {row["medicine"] for row in records["prescriptions"]} == {"Paracetamol", "Ibuprofen"}
    assert {row["report_no"] for row in records["reports"]} == {"LAB-1001", "RAD-1002"}      # other doctor's READY report included, not-ready excluded
    assert {row["id"] for row in records["appointments"]} == {1, 2}


def test_appointment_id_no_longer_filters():
    records = CityHospitalSource(_database()).records("7", "3", "1")
    assert {row["id"] for row in records["appointments"]} == {1, 2}


def test_records_without_doctor_scope_return_all_prescriptions():
    records = CityHospitalSource(_database()).records("7")
    assert {row["medicine"] for row in records["prescriptions"]} == {"Paracetamol", "Ibuprofen"}


def test_no_file_bytes_are_read_even_when_files_exist():
    records = CityHospitalSource(_database()).records("7", "3")
    assert records["files"] == []


def test_files_table_missing_is_fine():
    assert CityHospitalSource(_database(files_table=False)).records("7")["files"] == []


def test_only_current_allergies_and_never_history_or_reasons():
    records = CityHospitalSource(_database()).records("7", "3")
    assert [row["substance"] for row in records["allergies"]] == ["Penicillin"]
    flat = str(records)
    assert "entered by mistake" not in flat and "Peanuts" not in flat


def test_old_database_without_allergy_tables_still_works():
    records = CityHospitalSource(_database(allergy_tables=False)).records("7", "3")
    assert records["allergies"] == [] and records["allergy_status"] == {}
    assert records["patient"]["full_name"] == "Test Patient"
