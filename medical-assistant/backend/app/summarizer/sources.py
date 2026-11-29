from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date

from sqlalchemy import create_engine, text

from app.core import settings


class RecordSource(ABC):
    @abstractmethod
    def records(self, patient_id: str, doctor_id: str | None = None, appointment_id: str | None = None) -> dict: ...


class CityHospitalSource(RecordSource):
    """Read CityHospital records through SQL only; this package never imports portal models."""

    def __init__(self, url: str | None = None):
        self.url = url or settings.SUMMARIZER_DATABASE_URL or settings.MEDICAL_ASSISTANT_DATABASE_URL

    def records(self, patient_id: str, doctor_id: str | None = None, appointment_id: str | None = None) -> dict:
        if not self.url:
            return {"patient": {}, "appointments": [], "prescriptions": [], "reports": [], "files": [], "patient_records": [], "allergies": [], "allergy_status": {}}
        engine = create_engine(self.url)
        # No doctor / appointment filters: the summary is the patient's whole record, including other doctors' entries
        # (doctor_id and appointment_id stay in the signature for callers). File bytes are never read.
        params = {"patient_id": patient_id}
        with engine.connect() as connection:
            one = lambda sql: connection.execute(text(sql), params).mappings().first()
            many = lambda sql: [dict(row) for row in connection.execute(text(sql), params).mappings().all()]
            patient = dict(one("SELECT id, full_name, date_of_birth, gender FROM users WHERE id = :patient_id") or {})
            if patient.get("date_of_birth"):
                born = patient["date_of_birth"]
                if isinstance(born, date): patient["age"] = date.today().year - born.year - ((date.today().month, date.today().day) < (born.month, born.day))
            appointments = many("SELECT id, starts_at, status, reason, doctor_id FROM portal_appointments WHERE patient_id = :patient_id ORDER BY starts_at")
            prescriptions = many("SELECT p.id, p.issued_on, p.status, p.instructions, i.medicine, i.dosage, i.timing FROM portal_prescriptions p JOIN portal_prescription_items i ON i.prescription_id = p.id WHERE p.patient_id = :patient_id ORDER BY p.issued_on, i.position")
            reports = many("SELECT id, report_no, test_name, kind, scheduled_for, results, findings, impression, status FROM portal_lab_reports WHERE patient_id = :patient_id AND status = 'ready' ORDER BY scheduled_for")
            def optional(sql, first=False):
                """Run a query on a table an older database may lack. A SAVEPOINT keeps a Postgres transaction usable after a failure."""
                try:
                    with connection.begin_nested():
                        return (dict(one(sql) or {}) if first else many(sql))
                except Exception:
                    return {} if first else []
            records = optional("SELECT category, content, metadata, created_at FROM patient_records WHERE patient_id = :patient_id ORDER BY created_at")
            # Current allergies only (deleted_at IS NULL). The history table and deletion reasons are never read.
            allergies = optional("SELECT substance, reaction, severity, note FROM portal_patient_allergies WHERE patient_id = :patient_id AND deleted_at IS NULL ORDER BY id")
            allergy_status = optional("SELECT no_known_allergies, confirmed_at FROM portal_patient_allergy_status WHERE patient_id = :patient_id", first=True)
        return {"patient": patient, "appointments": appointments, "prescriptions": prescriptions, "reports": reports, "files": [], "patient_records": records, "allergies": allergies, "allergy_status": allergy_status}
