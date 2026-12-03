"""Reception portal logic (phase R1): resolve a scanned / typed code to an appointment, check the patient in, and
build the dashboard. Check-in uses the SAME fields and rules as the doctor's own check-in
(`POST /doctor/appointments/{id}/check-in`): it only sets `checked_in_at`; the existing queue (`build_queue`) does the rest,
so the doctor queue, the patient's appointment lock (`editable`) and the token order all keep working unchanged."""
import re
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.admin import AdminDepartment, AdminStaffProfile
from app.models.portal import PortalAppointment, PortalCheckinScan, PortalHospitalSettings, PortalNotification
from app.models.user import User
from app.services import availability as av
from app.services import patient_portal as pp
from app.services.portal_core import KARACHI, age_on, as_utc, build_queue, iso, local_day, utcnow

# `source` written on appointments the receptionist books at the desk (used by the future "Book appointment" screen
# and counted by the dashboard). Existing sources: "portal" (patient), "doctor_followup".
DESK_SOURCE = "reception"
CHECKABLE = ("confirmed",)

# "careon:" is printed since the rename; "cityhospital:" is still accepted so slips printed before it keep scanning.
QR_RE = re.compile(r"^(?:careon|cityhospital):appointment:(APT-?\d+):token:([A-Za-z]-?\d+)$", re.I)
BOOKING_RE = re.compile(r"^APT-?(\d+)$", re.I)
TOKEN_RE = re.compile(r"^([A-Za-z])-?(\d{1,3})$")


def norm_booking(digits: str) -> str:
    return f"APT-{int(digits):04d}"


def norm_token(letter: str, digits: str) -> str:
    return f"{letter.upper()}-{int(digits):02d}"


def parse_code(raw: str) -> dict | None:
    """-> {"booking_no": str|None, "token": str|None} or None when the text is not a CityHospital appointment code."""
    text = (raw or "").strip()
    m = QR_RE.match(text)
    if m:
        b = BOOKING_RE.match(m.group(1)); t = TOKEN_RE.match(m.group(2))
        return {"booking_no": norm_booking(b.group(1)), "token": norm_token(*t.groups())}
    m = BOOKING_RE.match(text)
    if m:
        return {"booking_no": norm_booking(m.group(1)), "token": None}
    m = TOKEN_RE.match(text)
    if m:
        return {"booking_no": None, "token": norm_token(*m.groups())}
    return None


def day_bounds(day):
    lo = datetime.combine(day, time(0, 0), tzinfo=KARACHI).astimezone(timezone.utc)
    return lo, lo + timedelta(days=1)


def today_appointments(db: Session, doctor_id: int | None = None, statuses=("confirmed", "completed")):
    lo, hi = day_bounds(local_day(utcnow()))
    q = select(PortalAppointment).where(PortalAppointment.starts_at >= lo, PortalAppointment.starts_at < hi, PortalAppointment.status.in_(statuses))
    if doctor_id is not None:
        q = q.where(PortalAppointment.doctor_id == doctor_id)
    return db.scalars(q.order_by(PortalAppointment.starts_at, PortalAppointment.id)).all()


def find_matches(db: Session, parsed: dict) -> list[PortalAppointment]:
    """Booking number is authoritative (any day / status, so we can say WHY it cannot be checked in).
    A bare token is only unique per doctor and day, so it is looked up among today's non-cancelled appointments."""
    if parsed["booking_no"]:
        a = db.scalar(select(PortalAppointment).where(PortalAppointment.booking_no == parsed["booking_no"]))
        return [a] if a else []
    return [a for a in today_appointments(db) if a.token_no == parsed["token"]]


def classify(a: PortalAppointment) -> str:
    """ok | cancelled | already_checked_in | not_today | not_checkable (same rules as the doctor check-in)."""
    if a.status == "cancelled":
        return "cancelled"
    if a.checked_in_at:
        return "already_checked_in"
    if local_day(a.starts_at) != local_day(utcnow()):
        return "not_today"
    if a.status not in CHECKABLE or a.visit_status != "scheduled":
        return "not_checkable"
    return "ok"


def lock(db: Session, appointment_id: int) -> PortalAppointment | None:
    return db.scalar(select(PortalAppointment).where(PortalAppointment.id == appointment_id).with_for_update())


def check_in(db: Session, a: PortalAppointment, user: User, method: str) -> None:
    """Caller has locked `a` and classify(a) == "ok". Sets the check-in, tells the doctor, commits."""
    a.checked_in_at, a.checked_in_by_id, a.check_in_method = utcnow(), user.id, method
    p = db.get(User, a.patient_id)
    db.add(PortalNotification(user_id=a.doctor_id, kind="patient_checked_in",
                              message=f"{p.full_name} checked in at reception (token {a.token_no}).",
                              data={"appointment_id": a.id, "patient_id": p.id, "patient_name": p.full_name, "token_no": a.token_no}))


def log_scan(db: Session, user: User, raw: str, method: str, result: str, appointment_id: int | None):
    s = PortalCheckinScan(receptionist_id=user.id, raw_input=(raw or "")[:200], method=method, result=result, appointment_id=appointment_id)
    db.add(s)
    return s


# ---------------------------------------------------------------- serializers
def dept_name(db: Session, doctor_id: int) -> str:
    staff = db.get(AdminStaffProfile, doctor_id)
    dep = db.get(AdminDepartment, staff.department_id) if staff and staff.department_id else None
    return dep.name if dep else ""


def grace_minutes(db: Session) -> int:
    return (db.get(PortalHospitalSettings, 1) or PortalHospitalSettings()).grace_minutes


def queue_entry(db: Session, a: PortalAppointment):
    rows = today_appointments(db, a.doctor_id)
    q = build_queue(rows, utcnow(), grace_minutes(db))
    return next((x for x in q["entries"] if x["appointment"].id == a.id), None), q


def appointment_card(db: Session, a: PortalAppointment) -> dict:
    p, d = db.get(User, a.patient_id), db.get(User, a.doctor_id)
    entry, _ = queue_entry(db, a) if local_day(a.starts_at) == local_day(utcnow()) and a.status != "cancelled" else (None, None)
    return {"id": a.id, "booking_no": a.booking_no, "token_no": a.token_no, "starts_at": iso(a.starts_at), "status": a.status,
            "visit_status": a.visit_status, "source": a.source, "room_label": a.room_label,
            "checked_in_at": iso(a.checked_in_at), "check_in_method": a.check_in_method,
            "queue_state": entry["state"] if entry else "none", "queue_position": entry["position"] if entry else None,
            "patient": {"id": p.id, "full_name": p.full_name, "age": age_on(p.date_of_birth), "gender": p.gender},
            "doctor": {"id": d.id, "full_name": d.full_name, "department": dept_name(db, d.id)}}


def scan_row(db: Session, s: PortalCheckinScan) -> dict:
    a = db.get(PortalAppointment, s.appointment_id) if s.appointment_id else None
    p = db.get(User, a.patient_id) if a else None
    d = db.get(User, a.doctor_id) if a else None
    return {"id": s.id, "at": iso(s.created_at), "method": s.method, "result": s.result, "raw_input": s.raw_input,
            "appointment_id": s.appointment_id, "patient_name": p.full_name if p else None, "token_no": a.token_no if a else None,
            "doctor_name": d.full_name if d else None}


def recent_scans(db: Session, limit: int = 10, recognised_only: bool = False) -> list[dict]:
    q = select(PortalCheckinScan).where(PortalCheckinScan.method.in_(("qr", "manual")))
    if recognised_only:
        q = q.where(PortalCheckinScan.result.in_(("checked_in", "already_checked_in")))
    return [scan_row(db, s) for s in db.scalars(q.order_by(PortalCheckinScan.created_at.desc(), PortalCheckinScan.id.desc()).limit(limit)).all()]


# ---------------------------------------------------------------- dashboard
def doctors_now(db: Session, now: datetime, today) -> list[dict]:
    out, minute = [], now.astimezone(KARACHI).hour * 60 + now.astimezone(KARACHI).minute
    grace = grace_minutes(db)
    for u in db.scalars(select(User).where(User.role == "doctor", User.is_active.is_(True)).order_by(User.full_name)).all():
        avail = av.load(db, u.id)
        sessions = avail.day(today)[0]
        rows = today_appointments(db, u.id)
        if not sessions and not rows:
            continue
        q = build_queue(rows, now, grace)
        serving = next((x["appointment"].token_no for x in q["entries"] if x["state"] == "in_progress"), None)
        free = pp.day_slot_details(db, u.id, today, enforce_window=False)
        within = any(av.mins(s["start_time"]) <= minute < av.mins(s["end_time"]) for s in sessions)
        state = "on_duty" if within else ("later" if sessions and minute < av.mins(sessions[0]["start_time"]) else "ended" if sessions else "no_session")
        room = next((s["room_label"] for s in sessions if s["room_label"]), "") or next((a.room_label for a in rows if a.room_label), "")
        out.append({"id": u.id, "full_name": u.full_name, "department": dept_name(db, u.id), "room_label": room, "state": state,
                    "now_serving": serving, "waiting": q["counts"]["waiting"], "next_free_slot": free[0]["time"] if free else None})
    return out


def dashboard(db: Session) -> dict:
    now = utcnow(); today = local_day(now)
    rows = today_appointments(db)
    grace = grace_minutes(db)
    by_doctor: dict[int, list] = {}
    for a in rows:
        by_doctor.setdefault(a.doctor_id, []).append(a)
    waiting = 0
    for docs in by_doctor.values():
        waiting += build_queue(docs, now, grace)["counts"]["waiting"]
    awaiting = [a for a in rows if a.status == "confirmed" and a.visit_status == "scheduled" and not a.checked_in_at]
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({x for a in rows for x in (a.patient_id, a.doctor_id)}))).all()} if rows else {}
    walkins = sorted([a for a in rows if a.source == DESK_SOURCE], key=lambda a: (as_utc(a.created_at), a.id), reverse=True)[:5]
    return {
        "server_now": iso(now), "grace_minutes": grace,
        "stats": {"appointments_today": len(rows), "booked_at_desk": sum(a.source == DESK_SOURCE for a in rows),
                  "checked_in": sum(bool(a.checked_in_at) for a in rows), "waiting_now": waiting,
                  "waiting_doctors": sum(1 for docs in by_doctor.values() if build_queue(docs, now, grace)["counts"]["waiting"]),
                  "awaiting_checkin": len(awaiting)},
        "doctors": doctors_now(db, now, today),
        "awaiting_checkin": [{"id": a.id, "patient_name": names.get(a.patient_id, ""), "doctor_id": a.doctor_id,
                              "doctor_name": names.get(a.doctor_id, ""), "token_no": a.token_no, "starts_at": iso(a.starts_at),
                              "booking_no": a.booking_no} for a in awaiting[:8]],
        "recent_walkins": [{"id": a.id, "patient_name": names.get(a.patient_id, ""), "doctor_name": names.get(a.doctor_id, ""),
                            "starts_at": iso(a.starts_at), "token_no": a.token_no, "checked_in": bool(a.checked_in_at)} for a in walkins],
        "last_scans": recent_scans(db, 5, recognised_only=True),
    }
