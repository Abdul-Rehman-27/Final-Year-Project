"""Doctor allergy endpoints and report cards (Phase 4). Prefix /api/v1/doctor, doctor role only.

Every route: signed-in doctor (router dependency) AND related(db, doctor, patient), otherwise 404.
Any related doctor may edit any allergy row; every change records who made it. History rows are append-only.
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.api.v1.routes.doctor import DoctorRoute, fail, related
from app.db.session import get_db
from app.models.portal import PortalLabReport, PortalLabReportFile
from app.models.user import User
from app.services import allergies as al
from app.services.portal_core import iso

router = APIRouter(prefix="/doctor", tags=["doctor allergies"], dependencies=[Depends(require_roles("doctor"))], route_class=DoctorRoute)


def _guard(db: Session, user: User, patient_id: int):
    if not related(db, user.id, patient_id):
        fail(404, "NOT_FOUND")


async def _json(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        fail(422, "VALIDATION_ERROR")
    if not isinstance(body, dict):
        fail(422, "VALIDATION_ERROR")
    return body


def _run(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except al.AllergyError as exc:
        fail(exc.status, exc.code)


@router.get("/patients/{patient_id}/allergies")
def get_allergies(patient_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    return al.overview(db, patient_id)


@router.post("/patients/{patient_id}/allergies", status_code=201)
async def add_allergy(patient_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    return _run(al.create, db, patient_id, user, await _json(request))


@router.patch("/patients/{patient_id}/allergies/{allergy_id}")
async def edit_allergy(patient_id: int, allergy_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    return _run(al.update, db, patient_id, allergy_id, user, await _json(request))


@router.delete("/patients/{patient_id}/allergies/{allergy_id}", status_code=204)
async def delete_allergy(patient_id: int, allergy_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    reason = request.query_params.get("reason")
    raw = await request.body()
    if raw:
        reason = (await _json(request)).get("reason", reason)
    _run(al.soft_delete, db, patient_id, allergy_id, user, reason)


@router.put("/patients/{patient_id}/allergy-status")
async def put_allergy_status(patient_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    body = await _json(request)
    return _run(al.set_status, db, patient_id, user, body.get("no_known_allergies"))


@router.get("/patients/{patient_id}/allergies/history")
def allergy_history(patient_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _guard(db, user, patient_id)
    return {"items": al.history(db, patient_id)}


def report_card(db: Session, r: PortalLabReport) -> dict:
    files = db.execute(select(PortalLabReportFile.id, PortalLabReportFile.name, PortalLabReportFile.content_type)
                       .where(PortalLabReportFile.report_id == r.id).order_by(PortalLabReportFile.id)).all()   # never reads file bytes
    return {"id": r.id, "report_no": r.report_no, "test_name": r.test_name, "kind": r.kind,
            "results": r.results or [], "findings": r.findings, "impression": r.impression, "comments": r.comments,
            "technique": r.technique, "reported_by_name": r.reported_by_name, "performed_at": iso(r.performed_at),
            "files": [{"id": f.id, "kind": "pdf" if f.content_type == "application/pdf" else "image", "caption": f.name} for f in files]}


@router.get("/patients/{patient_id}/report-cards")
def report_cards(patient_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """One card per READY report of the patient, from any doctor. Fast DB read, independent of the AI summary."""
    _guard(db, user, patient_id)
    rows = db.scalars(select(PortalLabReport).where(PortalLabReport.patient_id == patient_id, PortalLabReport.status == "ready")
                      .order_by(PortalLabReport.id.desc())).all()
    return {"items": [report_card(db, r) for r in rows]}
