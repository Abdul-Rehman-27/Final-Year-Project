"""Doctor-typed diagnoses and the whole-history summary (prefix /api/v1/doctor, doctor role only).

Every route: signed-in doctor AND related(db, doctor, patient), otherwise 404. Any related doctor may edit a patient's diagnoses.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.api.v1.routes.doctor import DoctorRoute, fail, related
from app.db.session import get_db
from app.models.portal import PortalPatientDiagnosis
from app.models.user import User
from app.services.medical_assistant_client import MedicalAssistantError, SummaryTimeoutError, summarize_history_text

router = APIRouter(prefix="/doctor", tags=["doctor diagnoses"], dependencies=[Depends(require_roles("doctor"))], route_class=DoctorRoute)
STATUS = "^(active|resolved)$"


class DiagnosisIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    status: str = Field(default="active", pattern=STATUS)
    noted_on: date | None = None
    note: str = Field(default="", max_length=500)


class DiagnosisPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    status: str | None = Field(default=None, pattern=STATUS)
    noted_on: date | None = None
    note: str | None = Field(default=None, max_length=500)


class HistorySummaryIn(BaseModel):
    format: str = Field(pattern="^(problem_based|timeline|narrative|sections)$")


def _guard(db: Session, user: User, patient_id: int):
    if not related(db, user.id, patient_id): fail(404, "NOT_FOUND")


def _row(d: PortalPatientDiagnosis) -> dict:
    return {"id": d.id, "name": d.name, "status": d.status, "noted_on": d.noted_on.isoformat() if d.noted_on else None, "note": d.note or ""}


def _rows(db: Session, patient_id: int):
    return db.scalars(select(PortalPatientDiagnosis).where(PortalPatientDiagnosis.patient_id == patient_id, PortalPatientDiagnosis.deleted_at.is_(None)).order_by(PortalPatientDiagnosis.id)).all()


def _own(db: Session, patient_id: int, diagnosis_id: int) -> PortalPatientDiagnosis:
    row = db.get(PortalPatientDiagnosis, diagnosis_id)
    if not row or row.patient_id != patient_id or row.deleted_at: fail(404, "NOT_FOUND")
    return row


@router.get("/patients/{patient_id}/diagnoses")
def list_diagnoses(patient_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    return {"diagnoses": [_row(d) for d in _rows(db, patient_id)]}


@router.post("/patients/{patient_id}/diagnoses", status_code=201)
def add_diagnosis(patient_id: int, payload: DiagnosisIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    row = PortalPatientDiagnosis(patient_id=patient_id, name=payload.name.strip(), status=payload.status, noted_on=payload.noted_on, note=payload.note.strip(), created_by_doctor_id=user.id)
    db.add(row); db.commit(); db.refresh(row)
    return _row(row)


@router.patch("/patients/{patient_id}/diagnoses/{diagnosis_id}")
def update_diagnosis(patient_id: int, diagnosis_id: int, payload: DiagnosisPatch, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    row = _own(db, patient_id, diagnosis_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        if value is not None or key == "noted_on": setattr(row, key, value.strip() if isinstance(value, str) else value)
    row.updated_by_doctor_id, row.updated_at = user.id, datetime.utcnow()
    db.commit(); db.refresh(row)
    return _row(row)


@router.delete("/patients/{patient_id}/diagnoses/{diagnosis_id}", status_code=204)
def delete_diagnosis(patient_id: int, diagnosis_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    row = _own(db, patient_id, diagnosis_id)
    row.deleted_at = datetime.utcnow()
    db.commit()


@router.post("/patients/{patient_id}/history-summary")
async def history_summary(patient_id: int, payload: HistorySummaryIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Whole-history summary in the chosen format, built from the records and this patient's saved diagnoses. Nothing is stored."""
    _guard(db, user, patient_id)
    diagnoses = [_row(d) for d in _rows(db, patient_id)]
    try: return await summarize_history_text(str(patient_id), payload.format, diagnoses)
    except SummaryTimeoutError: fail(504, "HISTORY_TIMEOUT")
    except MedicalAssistantError: fail(503, "HISTORY_UNAVAILABLE")
