"""Allergy records (Phase 4). Every change and its history row are written in ONE transaction (one commit).

Callers are responsible for the authorization check (signed-in doctor AND related patient) before using this module.
Logs carry ids and actions only, never allergy text.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.portal import PortalPatientAllergy, PortalPatientAllergyHistory, PortalPatientAllergyStatus
from app.models.user import User
from app.services.portal_core import iso

log = logging.getLogger("allergies")

SEVERITIES = ("", "mild", "moderate", "severe")
FIELDS = ("substance", "reaction", "severity", "note")
MIN_REASON = 5


class AllergyError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def clean_reason(reason) -> str:
    text = reason.strip() if isinstance(reason, str) else ""
    if len(text) < MIN_REASON or len(text) > 500:
        raise AllergyError(422, "REASON_REQUIRED")
    return text


def clean_fields(data: dict, partial: bool) -> dict:
    """Validate and trim allergy fields. partial=True (PATCH) only returns the keys that were sent."""
    out = {}
    limits = {"substance": 120, "reaction": 200, "severity": 20, "note": 500}
    for key in FIELDS:
        if key not in data:
            if key == "substance" and not partial:
                raise AllergyError(422, "VALIDATION_ERROR")
            continue
        value = data[key]
        if value is None and key != "substance":
            value = ""
        if not isinstance(value, str):
            raise AllergyError(422, "VALIDATION_ERROR")
        value = value.strip()
        if key == "substance" and not value:
            raise AllergyError(422, "VALIDATION_ERROR")
        if len(value) > limits[key]:
            raise AllergyError(422, "VALIDATION_ERROR")
        if key == "severity" and value.lower() not in SEVERITIES:
            raise AllergyError(422, "VALIDATION_ERROR")
        out[key] = value.lower() if key == "severity" else value
    return out


def snapshot(row: PortalPatientAllergy) -> dict:
    return {"substance": row.substance, "reaction": row.reaction, "severity": row.severity, "note": row.note}


def _history(db: Session, patient_id: int, allergy_id, action: str, doctor: User, *, reason=None, before=None, after=None):
    db.add(PortalPatientAllergyHistory(
        patient_id=patient_id, allergy_id=allergy_id, action=action, changed_by_doctor_id=doctor.id,
        changed_by_name=doctor.full_name, changed_at=_now(), reason=reason, before=before, after=after))


def _current(db: Session, patient_id: int, allergy_id: int) -> PortalPatientAllergy:
    row = db.get(PortalPatientAllergy, allergy_id)
    if row is None or row.patient_id != patient_id or row.deleted_at is not None:
        raise AllergyError(404, "NOT_FOUND")
    return row


def current_rows(db: Session, patient_id: int) -> list[PortalPatientAllergy]:
    """The only read path for live allergies: always excludes soft-deleted rows."""
    return list(db.scalars(select(PortalPatientAllergy).where(
        PortalPatientAllergy.patient_id == patient_id, PortalPatientAllergy.deleted_at.is_(None)
    ).order_by(PortalPatientAllergy.id)).all())


def _doctor_name(db: Session, doctor_id) -> str | None:
    u = db.get(User, doctor_id) if doctor_id else None
    return u.full_name if u else None


def row_dict(db: Session, row: PortalPatientAllergy) -> dict:
    last_id = row.updated_by_doctor_id or row.created_by_doctor_id
    return {
        "id": row.id, **snapshot(row),
        "created_by_doctor_id": row.created_by_doctor_id, "created_by_name": _doctor_name(db, row.created_by_doctor_id),
        "created_at": iso(row.created_at),
        "last_changed_by_doctor_id": last_id, "last_changed_by_name": _doctor_name(db, last_id),
        "last_changed_at": iso(row.updated_at or row.created_at),
    }


def overview(db: Session, patient_id: int) -> dict:
    rows = current_rows(db, patient_id)
    status = db.get(PortalPatientAllergyStatus, patient_id)
    return {
        "items": [row_dict(db, r) for r in rows],
        "no_known_allergies": bool(status and status.no_known_allergies and not rows),
        "status": ({"confirmed_by_doctor_id": status.confirmed_by_doctor_id,
                    "confirmed_by_name": _doctor_name(db, status.confirmed_by_doctor_id),
                    "confirmed_at": iso(status.confirmed_at)} if status else None),
    }


def _clear_status(db: Session, patient_id: int, doctor: User):
    status = db.get(PortalPatientAllergyStatus, patient_id)
    if status is not None:
        _history(db, patient_id, None, "status_cleared", doctor,
                 before={"no_known_allergies": True, "confirmed_by_doctor_id": status.confirmed_by_doctor_id})
        db.delete(status)


def create(db: Session, patient_id: int, doctor: User, data: dict) -> dict:
    fields = clean_fields(data, partial=False)
    try:
        _clear_status(db, patient_id, doctor)
        row = PortalPatientAllergy(patient_id=patient_id, created_by_doctor_id=doctor.id, created_at=_now(),
                                   substance=fields["substance"], reaction=fields.get("reaction", ""),
                                   severity=fields.get("severity", ""), note=fields.get("note", ""))
        db.add(row); db.flush()
        _history(db, patient_id, row.id, "created", doctor, after=snapshot(row))
        db.commit()
    except Exception:
        db.rollback(); raise
    log.info("allergy created id=%s patient=%s doctor=%s", row.id, patient_id, doctor.id)
    return row_dict(db, row)


def update(db: Session, patient_id: int, allergy_id: int, doctor: User, data: dict) -> dict:
    fields = clean_fields(data, partial=True)
    row = _current(db, patient_id, allergy_id)
    before = snapshot(row)
    changed = {k: v for k, v in fields.items() if before[k] != v}
    if not changed:
        return row_dict(db, row)           # nothing changed: no write, no history row
    try:
        for k, v in changed.items():
            setattr(row, k, v)
        row.updated_by_doctor_id, row.updated_at = doctor.id, _now()
        _history(db, patient_id, row.id, "updated", doctor, before={k: before[k] for k in changed}, after=changed)
        db.commit()
    except Exception:
        db.rollback(); raise
    log.info("allergy updated id=%s patient=%s doctor=%s", row.id, patient_id, doctor.id)
    return row_dict(db, row)


def soft_delete(db: Session, patient_id: int, allergy_id: int, doctor: User, reason) -> None:
    reason = clean_reason(reason)
    row = _current(db, patient_id, allergy_id)
    before = snapshot(row)
    try:
        row.deleted_at, row.deleted_by_doctor_id, row.deletion_reason = _now(), doctor.id, reason
        _history(db, patient_id, row.id, "deleted", doctor, reason=reason, before=before)
        db.commit()
    except Exception:
        db.rollback(); raise
    log.info("allergy deleted id=%s patient=%s doctor=%s", row.id, patient_id, doctor.id)


def set_status(db: Session, patient_id: int, doctor: User, no_known_allergies) -> dict:
    if type(no_known_allergies) is not bool:
        raise AllergyError(422, "VALIDATION_ERROR")
    if no_known_allergies and current_rows(db, patient_id):
        raise AllergyError(409, "ALLERGIES_EXIST")
    status = db.get(PortalPatientAllergyStatus, patient_id)
    if no_known_allergies == bool(status):
        return overview(db, patient_id)    # already in that state: no write, no history row
    try:
        if no_known_allergies:
            db.add(PortalPatientAllergyStatus(patient_id=patient_id, no_known_allergies=True,
                                              confirmed_by_doctor_id=doctor.id, confirmed_at=_now()))
            _history(db, patient_id, None, "status_set", doctor, after={"no_known_allergies": True})
        else:
            _clear_status(db, patient_id, doctor)
        db.commit()
    except Exception:
        db.rollback(); raise
    log.info("allergy status %s patient=%s doctor=%s", "set" if no_known_allergies else "cleared", patient_id, doctor.id)
    return overview(db, patient_id)


def history(db: Session, patient_id: int) -> list[dict]:
    """Full trail, newest first, deleted records included. Never merged or hidden."""
    rows = db.scalars(select(PortalPatientAllergyHistory).where(PortalPatientAllergyHistory.patient_id == patient_id)
                      .order_by(PortalPatientAllergyHistory.changed_at.desc(), PortalPatientAllergyHistory.id.desc())).all()
    label = {"created": "created", "updated": "edited", "deleted": "deleted",
             "status_set": "no_known_allergies_set", "status_cleared": "no_known_allergies_cleared"}
    out = []
    for h in rows:
        item = {"id": h.id, "allergy_id": h.allergy_id, "action": label[h.action],
                "changed_by_doctor_id": h.changed_by_doctor_id, "changed_by_name": h.changed_by_name,
                "changed_at": iso(h.changed_at), "reason": h.reason if h.action == "deleted" else None}
        if h.action == "updated":
            item["changes"] = [{"field": k, "from": (h.before or {}).get(k), "to": (h.after or {}).get(k)} for k in (h.after or {})]
        if h.action == "deleted":
            item["deleted"] = True
            item["details"] = h.before
        if h.action == "created":
            item["details"] = h.after
        out.append(item)
    return out
