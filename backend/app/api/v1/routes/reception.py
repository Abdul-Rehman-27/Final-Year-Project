"""Reception portal API (/api/v1/reception). Only users with role `receptionist`.
Errors are {"detail": "CODE"} like the doctor / patient portals: NOT_FOUND 404, VALIDATION_ERROR 422,
ALREADY_CHECKED_IN / NOT_TODAY / CANCELLED / INVALID_TRANSITION 409. Scan outcomes are NOT errors: /check-in/scan answers 200 with `result`."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.portal import PortalAppointment, PortalHospitalSettings
from app.models.user import User
from app.services import reception as svc
from app.services.phone_scanner import hub as phone_hub
from app.services.portal_core import age_on, iso, utcnow


class ReceptionRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def wrapped(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                return JSONResponse(status_code=422, content={"detail": "VALIDATION_ERROR"})
        return wrapped


router = APIRouter(prefix="/reception", tags=["reception portal"], dependencies=[Depends(require_roles("receptionist"))], route_class=ReceptionRoute)


def fail(status: int, code: str):
    raise HTTPException(status_code=status, detail=code)


class ScanBody(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    method: Literal["qr", "manual"] = "manual"


@router.get("/profile")
def profile(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"id": user.id, "full_name": user.full_name, "role": user.role}


@router.get("/hospital-info")
def hospital_info(db: Session = Depends(get_db)):
    row = db.get(PortalHospitalSettings, 1)
    if not row:
        fail(503, "DASHBOARD_UNAVAILABLE")
    return {k: getattr(row, k) for k in ("name", "address", "phone", "email", "open_hours", "timezone", "grace_minutes")}


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    try:
        return svc.dashboard(db)
    except HTTPException:
        raise
    except Exception:
        fail(503, "DASHBOARD_UNAVAILABLE")


@router.get("/scans")
def scans(limit: int = Query(10, ge=1, le=50), db: Session = Depends(get_db)):
    return {"items": svc.recent_scans(db, limit)}


@router.post("/check-in/scan")
def scan(body: ScanBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Resolve a scanned QR value / typed token / booking number and check the patient in.
    result: checked_in | already_checked_in | not_recognised | not_today | cancelled | not_checkable | ambiguous."""
    parsed = svc.parse_code(body.code)
    matches = svc.find_matches(db, parsed) if parsed else []
    if not matches:
        s = svc.log_scan(db, user, body.code, body.method, "not_recognised", None); db.commit()
        return {"result": "not_recognised", "scan": svc.scan_row(db, s)}
    if len(matches) > 1:     # a bare token such as A-07 can exist for two doctors of one department on the same day
        s = svc.log_scan(db, user, body.code, body.method, "ambiguous", None); db.commit()
        return {"result": "ambiguous", "candidates": [svc.appointment_card(db, a) for a in matches], "scan": svc.scan_row(db, s)}
    a = svc.lock(db, matches[0].id)
    result = svc.classify(a)
    if result == "ok":
        svc.check_in(db, a, user, body.method); result = "checked_in"
    s = svc.log_scan(db, user, body.code, body.method, result, a.id)
    db.commit()
    out = {"result": result, "appointment": svc.appointment_card(db, a), "scan": svc.scan_row(db, s)}
    if parsed["token"] and parsed["booking_no"] and a.token_no != parsed["token"]:
        out["token_changed"] = True       # the printed QR is older than the appointment (it was moved); reprint the slip
    return out


@router.post("/appointments/{appointment_id}/check-in")
def check_in_by_id(appointment_id: int, method: Literal["desk", "manual"] = Query("desk"), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Check-in button on the dashboard / lists, or picking one candidate of an `ambiguous` scan."""
    a = svc.lock(db, appointment_id)
    if not a:
        fail(404, "NOT_FOUND")
    result = svc.classify(a)
    if result != "ok":
        db.rollback()
        fail(409, {"already_checked_in": "ALREADY_CHECKED_IN", "not_today": "NOT_TODAY", "cancelled": "CANCELLED"}.get(result, "INVALID_TRANSITION"))
    svc.check_in(db, a, user, method)
    if method == "manual":
        svc.log_scan(db, user, a.token_no or a.booking_no or "", "manual", "checked_in", a.id)
    db.commit()
    return svc.appointment_card(db, a)


@router.get("/appointments/{appointment_id}/token")
def token_slip(appointment_id: int, db: Session = Depends(get_db)):
    """Data for the printable token slip (same shape as the patient's /patient/appointments/{id}/token)."""
    a = db.get(PortalAppointment, appointment_id)
    if not a or a.status not in ("confirmed", "completed") or not a.token_no:
        fail(404, "NOT_FOUND")
    c = svc.appointment_card(db, a); h = db.get(PortalHospitalSettings, 1) or PortalHospitalSettings()
    return {"id": a.id, "booking_no": a.booking_no, "starts_at": iso(a.starts_at), "doctor_id": a.doctor_id, "doctor_name": c["doctor"]["full_name"],
            "department": c["doctor"]["department"] or None, "status": a.status, "visit_status": a.visit_status, "token_no": a.token_no,
            "room_label": a.room_label, "patient": {k: c["patient"][k] for k in ("id", "full_name", "age", "gender")},
            "hospital": {"name": h.name, "address": h.address, "phone": h.phone, "email": h.email, "open_hours": h.open_hours, "emergency_number": h.emergency_number or ""}}


# ---------- phone scanner pairing (the phone side is the public /phone-scanner router) ----------
@router.post("/phone-scanner/session")
def phone_session(user: User = Depends(get_current_user)):
    """Open (or reuse) this receptionist's pairing. `secret` goes into the link opened on the phone."""
    s = phone_hub.open(user.id)
    return {"id": s.id, "secret": s.secret}


@router.get("/phone-scanner/session/{session_id}")
def phone_poll(session_id: str, after: int = Query(0, ge=0), user: User = Depends(get_current_user)):
    out = phone_hub.poll(session_id, user.id, after)
    if out is None:
        fail(404, "NOT_FOUND")
    return out


@router.delete("/phone-scanner/session/{session_id}")
def phone_close(session_id: str, user: User = Depends(get_current_user)):
    if not phone_hub.close(session_id, user.id):
        fail(404, "NOT_FOUND")
    return {"ok": True}


@router.post("/phone-scanner/session/{session_id}/launch")
def phone_launch(session_id: str, user: User = Depends(get_current_user)):
    """\"Open on phone\": asks the USB helper on this PC to open the scanner page on the attached phone right now."""
    if not phone_hub.request_launch(session_id, user.id):
        fail(404, "NOT_FOUND")
    return {"ok": True}
