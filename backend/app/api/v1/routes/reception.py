"""Reception portal API (/api/v1/reception). Only users with role `receptionist`.
Errors are {"detail": "CODE"} like the doctor / patient portals: NOT_FOUND 404, VALIDATION_ERROR 422,
ALREADY_CHECKED_IN / NOT_TODAY / CANCELLED / INVALID_TRANSITION 409. Scan outcomes are NOT errors: /check-in/scan answers 200 with `result`."""
from datetime import date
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
from app.services import reception_desk as desk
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


# ================================================================ phase R2: desk booking, lists, queue, slots
DayPart = Literal["morning", "afternoon", "evening"]


class NewPatientBody(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=7, max_length=20, pattern=r"^[0-9+()\- ]+$")
    gender: Literal["male", "female", "other"] | None = None
    date_of_birth: date | None = None
    email: str | None = Field(None, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class DeskBookBody(BaseModel):
    patient_id: int
    doctor_id: int
    date: str
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    reason: str = Field("", max_length=200)
    check_in_now: bool = False


class DeskStatusBody(BaseModel):
    status: Literal["booked", "checked_in"]


@router.get("/departments")
def departments(db: Session = Depends(get_db)):
    """Specialities that have at least one bookable doctor."""
    return {"items": desk.departments(db)}


@router.get("/doctors")
def doctors(department_id: int | None = None, q: str | None = Query(None, max_length=100), db: Session = Depends(get_db)):
    return {"items": desk.doctors(db, department_id, q)}


@router.get("/patients")
def search_patients(q: str = Query("", max_length=100), db: Session = Depends(get_db)):
    """Find a patient by name, phone, e-mail or patient number (P-00012). At least 2 characters."""
    return {"items": desk.search_patients(db, q)}


@router.post("/patients", status_code=201)
def new_patient(body: NewPatientBody, db: Session = Depends(get_db)):
    """Register a walk-in patient at the desk (409 PATIENT_EXISTS / EMAIL_TAKEN)."""
    if body.date_of_birth and body.date_of_birth > date.today():
        fail(422, "VALIDATION_ERROR")
    return desk.patient_dict(desk.register_walkin(db, body.full_name, body.phone, body.gender, body.date_of_birth, body.email))


@router.get("/doctors/{doctor_id}/slots")
def doctor_slots(doctor_id: int, date: str | None = None, db: Session = Depends(get_db)):
    """Whole day for one doctor: slots with state free | booked | past | closed, plus the earliest free one."""
    return desk.doctor_slots(db, doctor_id, desk.day_or_today(date))


@router.get("/slots")
def slots(date: str | None = None, department_id: int | None = None, q: str | None = Query(None, max_length=100),
          part: DayPart | None = None, db: Session = Depends(get_db)):
    """Doctor slots screen: every doctor working that day with all slots (free / booked / past)."""
    return desk.slots_overview(db, desk.day_or_today(date), department_id, q, part)


@router.post("/appointments", status_code=201)
def book(body: DeskBookBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Book a walk-in (source = reception). Same rules as online booking: SLOT_UNAVAILABLE / SLOT_IN_PAST / PATIENT_OVERLAP /
    DOCTOR_LIMIT_REACHED / TOO_FAR_AHEAD. `check_in_now` puts the patient straight into the doctor's queue (today only)."""
    a = desk.book_walkin(db, user, body.patient_id, body.doctor_id, body.date, body.time, body.reason, body.check_in_now)
    return svc.appointment_card(db, a)


@router.get("/appointments")
def list_appointments(date: str | None = None, q: str | None = Query(None, max_length=100), department_id: int | None = None,
                      doctor_id: int | None = None, tab: Literal["all", "awaiting", "checked_in", "completed"] = "all",
                      db: Session = Depends(get_db)):
    return desk.appointments(db, desk.day_or_today(date), q, department_id, doctor_id, tab)


@router.patch("/appointments/{appointment_id}/status")
def change_status(appointment_id: int, body: DeskStatusBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Booked -> Checked in (adds the patient to the doctor's queue) or back, before the doctor calls them."""
    a = desk.set_status(db, user, appointment_id, body.status)
    return svc.appointment_card(db, a)


@router.get("/queue")
def queue(date: str | None = None, department_id: int | None = None, doctor_id: int | None = None, part: DayPart | None = None,
          db: Session = Depends(get_db)):
    """Live queue of every doctor (one column each): in progress, waiting, holding (grace) and not arrived."""
    return desk.queue_board(db, desk.day_or_today(date), department_id, doctor_id, part)
