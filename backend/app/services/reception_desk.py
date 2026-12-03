"""Reception portal phase R2: Book appointment (walk-in), Appointments list, all-doctor Patient queue and Doctor slots.

Everything reuses the existing booking engine (`patient_portal.book` / `validate_slot`, the doctor's availability in
`availability`, tokens from `portal_core.assign_token`) and the existing queue (`build_queue`). Desk bookings are normal
confirmed appointments with `source = "reception"`, so the doctor queue, the patient portal and the dashboard see them
exactly like online bookings."""
import secrets
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.admin import AdminDepartment, AdminStaffProfile
from app.models.portal import PortalAppointment
from app.models.user import User
from app.services import availability as av
from app.services import patient_portal as pp
from app.services import reception as rc
from app.services.portal_core import KARACHI, age_on, as_utc, build_queue, iso, local_day, utcnow

DAY_PARTS = {"morning": (0, 12 * 60), "afternoon": (12 * 60, 17 * 60), "evening": (17 * 60, 24 * 60)}
ACTIVE = ("pending", "confirmed")
WALKIN_EMAIL_DOMAIN = "walkin.cityhospital.local"   # placeholder e-mail for patients registered at the desk


def fail(status: int, code: str):
    raise HTTPException(status_code=status, detail=code)


def today() -> date:
    return local_day(utcnow())


def day_or_today(value: str | None) -> date:
    return pp.parse_day(value) if value else today()


def minute_of(dt) -> int:
    loc = as_utc(dt).astimezone(KARACHI)
    return loc.hour * 60 + loc.minute


def in_part(minute: int, part: str | None) -> bool:
    if not part:
        return True
    lo, hi = DAY_PARTS[part]
    return lo <= minute < hi


# ---------------------------------------------------------------- patients
def patient_dict(u: User) -> dict:
    email = u.email if not u.email.endswith("@" + WALKIN_EMAIL_DOMAIN) else None
    return {"id": u.id, "full_name": u.full_name, "phone": u.phone or "", "email": email, "gender": u.gender,
            "date_of_birth": u.date_of_birth.isoformat() if u.date_of_birth else None, "age": age_on(u.date_of_birth),
            "patient_no": f"P-{u.id:05d}"}


def search_patients(db: Session, q: str, limit: int = 8) -> list[dict]:
    text = (q or "").strip()
    if len(text) < 2:
        return []
    like = f"%{text.lower()}%"
    conds = [User.full_name.ilike(like), User.email.ilike(like)]
    digits = "".join(ch for ch in text if ch.isdigit())
    if digits:
        conds.append(User.phone.ilike(f"%{digits}%"))
        if text.upper().startswith("P-") or text.isdigit():
            conds.append(User.id == int(digits))
    rows = db.scalars(select(User).where(User.role == "patient", User.is_active.is_(True), or_(*conds))
                      .order_by(User.full_name).limit(limit)).all()
    return [patient_dict(u) for u in rows]


def register_walkin(db: Session, full_name: str, phone: str, gender: str | None, date_of_birth: date | None, email: str | None) -> User:
    """Create a patient account for someone who came to the desk. They can claim it later with "forgot password"
    when an e-mail was given; otherwise a placeholder address is stored (never shown)."""
    name = " ".join(full_name.split())
    phone = phone.strip()
    if email:
        email = email.strip().lower()
        if db.scalar(select(User).where(User.email == email, User.role == "patient")):
            fail(409, "EMAIL_TAKEN")
    if phone and db.scalar(select(User).where(User.phone == phone, User.role == "patient", User.full_name.ilike(name))):
        fail(409, "PATIENT_EXISTS")
    u = User(full_name=name, email=email or f"walkin-{secrets.token_hex(6)}@{WALKIN_EMAIL_DOMAIN}",
             password_hash=hash_password(secrets.token_urlsafe(24)), role="patient", phone=phone or None,
             gender=gender, date_of_birth=date_of_birth)
    db.add(u); db.commit(); db.refresh(u)
    return u


# ---------------------------------------------------------------- doctors / slots
def departments(db: Session) -> list[dict]:
    seen = {}
    for d in pp.bookable_doctors(db):
        seen.setdefault(d["department_id"], {"id": d["department_id"], "name": d["department"], "doctors": 0})["doctors"] += 1
    return sorted(seen.values(), key=lambda x: x["name"])


def doctors(db: Session, department_id: int | None = None, q: str | None = None) -> list[dict]:
    text = (q or "").strip().lower()
    out = []
    for d in pp.bookable_doctors(db, department_id):
        if text and text not in d["full_name"].lower():
            continue
        out.append(d)
    return out


def slot_board(db: Session, doctor_id: int, day: date) -> list[dict]:
    """Every slot of the doctor's day with its state: free | booked | past. (Free = what the patient portal would offer.)"""
    avail = av.load(db, doctor_id)
    grid = avail.grid(day)
    if not grid:
        return []
    lo = datetime.combine(day, time(0, 0), tzinfo=KARACHI).astimezone(timezone.utc)
    busy = []
    for a in db.scalars(select(PortalAppointment).where(
            PortalAppointment.doctor_id == doctor_id, PortalAppointment.status.in_(ACTIVE),
            PortalAppointment.starts_at >= lo - timedelta(hours=3), PortalAppointment.starts_at < lo + timedelta(days=1))).all():
        st = as_utc(a.starts_at); busy.append((st, st + timedelta(minutes=av.appointment_minutes(avail, a))))
    now, out = utcnow(), []
    window_closed = pp.too_far(day)
    for g in grid:
        cur = datetime.combine(day, time(int(g["time"][:2]), int(g["time"][3:])), tzinfo=KARACHI).astimezone(timezone.utc)
        end = cur + timedelta(minutes=g["slot_minutes"])
        if cur <= now:
            state = "past"
        elif any(cur < b_end and b_start < end for b_start, b_end in busy):
            state = "booked"
        else:
            state = "closed" if window_closed else "free"
        out.append({**g, "state": state})
    return out


def doctor_slots(db: Session, doctor_id: int, day: date, part: str | None = None) -> dict:
    board = [s for s in slot_board(db, doctor_id, day) if in_part(av.mins(s["time"]), part)]
    free = [s["time"] for s in board if s["state"] == "free"]
    return {"date": day.isoformat(), "slots": board, "earliest_free": free[0] if free else None,
            "slot_minutes": board[0]["slot_minutes"] if board else None,
            "room_label": next((s["room_label"] for s in board if s["room_label"]), "")}


def slots_overview(db: Session, day: date, department_id: int | None = None, q: str | None = None, part: str | None = None) -> dict:
    rows = []
    for d in doctors(db, department_id, q):
        s = doctor_slots(db, d["id"], day, part)
        if not s["slots"]:
            continue
        rows.append({**d, **s})
    rows.sort(key=lambda r: (r["earliest_free"] is None, r["earliest_free"] or "", r["full_name"]))
    return {"date": day.isoformat(), "server_now": iso(utcnow()), "doctors": rows}


# ---------------------------------------------------------------- booking
def book_walkin(db: Session, user: User, patient_id: int, doctor_id: int, day_text: str, hhmm: str, reason: str, check_in_now: bool) -> PortalAppointment:
    patient = db.get(User, patient_id)
    if not patient or patient.role != "patient" or not patient.is_active:
        fail(404, "PATIENT_NOT_FOUND")
    if check_in_now and pp.parse_day(day_text) != today():
        fail(422, "CHECK_IN_NOT_TODAY")
    extra = {"source": rc.DESK_SOURCE, "reason": (reason or "").strip()[:200] or None, "booked_by_id": user.id}

    def before_commit(a):
        if check_in_now:
            rc.check_in(db, a, user, "desk")
    return pp.book(db, patient, doctor_id, day_text, hhmm, extra=extra, before_commit=before_commit)


# ---------------------------------------------------------------- appointments list
def desk_status(a: PortalAppointment) -> str:
    """booked | pending | checked_in | in_progress | completed | incomplete | cancelled"""
    if a.status == "cancelled":
        return "cancelled"
    if a.visit_status in ("completed", "in_progress", "incomplete"):
        return a.visit_status
    if a.status == "completed":
        return "completed"
    if a.checked_in_at:
        return "checked_in"
    return "pending" if a.status == "pending" else "booked"


def can_toggle(a: PortalAppointment) -> bool:
    """The receptionist may switch Booked <-> Checked in only on the day, before the doctor starts the visit."""
    return a.status == "confirmed" and a.visit_status == "scheduled" and local_day(a.starts_at) == today()


def row(db: Session, a: PortalAppointment, users: dict, depts: dict) -> dict:
    p, d = users.get(a.patient_id), users.get(a.doctor_id)
    return {"id": a.id, "booking_no": a.booking_no, "token_no": a.token_no, "starts_at": iso(a.starts_at),
            "status": desk_status(a), "source": "desk" if a.source == rc.DESK_SOURCE else "online", "reason": a.reason or "",
            "room_label": a.room_label, "checked_in_at": iso(a.checked_in_at), "can_change": can_toggle(a),
            "patient": {"id": p.id, "full_name": p.full_name, "age": age_on(p.date_of_birth), "phone": p.phone or ""} if p else None,
            "doctor": {"id": d.id, "full_name": d.full_name, "department": depts.get(a.doctor_id, "")} if d else None}


def _dept_names(db: Session, doctor_ids) -> dict:
    out = {}
    for s in db.scalars(select(AdminStaffProfile).where(AdminStaffProfile.user_id.in_(set(doctor_ids) or {-1}))).all():
        dep = db.get(AdminDepartment, s.department_id) if s.department_id else None
        out[s.user_id] = dep.name if dep else ""
    return out


TABS = {"all": None, "awaiting": ("booked", "pending"), "checked_in": ("checked_in", "in_progress"), "completed": ("completed", "incomplete")}


def appointments(db: Session, day: date, q: str | None = None, department_id: int | None = None, doctor_id: int | None = None,
                 tab: str = "all") -> dict:
    lo, hi = rc.day_bounds(day)
    query = select(PortalAppointment).where(PortalAppointment.starts_at >= lo, PortalAppointment.starts_at < hi)
    if doctor_id:
        query = query.where(PortalAppointment.doctor_id == doctor_id)
    rows = db.scalars(query.order_by(PortalAppointment.starts_at, PortalAppointment.id)).all()
    ids = {x for a in rows for x in (a.patient_id, a.doctor_id)}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids or {-1}))).all()}
    depts = _dept_names(db, {a.doctor_id for a in rows})
    if department_id:
        dep = db.get(AdminDepartment, department_id)
        rows = [a for a in rows if dep and depts.get(a.doctor_id) == dep.name]
    text = (q or "").strip().lower()
    if text:
        rows = [a for a in rows if text in (users[a.patient_id].full_name.lower() if a.patient_id in users else "")
                or text in (a.token_no or "").lower() or text in (a.booking_no or "").lower()]
    items = [row(db, a, users, depts) for a in rows]
    items = [i for i in items if i["status"] != "cancelled"] + [i for i in items if i["status"] == "cancelled"]
    counts = {k: sum(1 for i in items if v is None or i["status"] in v) for k, v in TABS.items()}
    if TABS.get(tab):
        items = [i for i in items if i["status"] in TABS[tab]]
    return {"date": day.isoformat(), "server_now": iso(utcnow()), "counts": counts, "items": items}


def set_status(db: Session, user: User, appointment_id: int, status: str) -> PortalAppointment:
    a = rc.lock(db, appointment_id)
    if not a:
        fail(404, "NOT_FOUND")
    if status == "checked_in":
        result = rc.classify(a)
        if result != "ok":
            db.rollback()
            fail(409, {"already_checked_in": "ALREADY_CHECKED_IN", "not_today": "NOT_TODAY", "cancelled": "CANCELLED"}.get(result, "INVALID_TRANSITION"))
        rc.check_in(db, a, user, "desk")
    else:   # back to "booked": undo a check-in made by mistake (only before the doctor calls the patient)
        if not a.checked_in_at or not can_toggle(a):
            db.rollback()
            fail(409, "INVALID_TRANSITION")
        a.checked_in_at, a.checked_in_by_id, a.check_in_method = None, None, None
    db.commit()
    return a


# ---------------------------------------------------------------- queue (all doctors)
QUEUE_STATES = {"in_progress": "in_progress", "waiting": "waiting", "holding": "holding", "later": "not_arrived", "grace_expired": "not_arrived"}


def queue_board(db: Session, day: date, department_id: int | None = None, doctor_id: int | None = None, part: str | None = None) -> dict:
    now, grace = utcnow(), rc.grace_minutes(db)
    lo, hi = rc.day_bounds(day)
    rows = db.scalars(select(PortalAppointment).where(PortalAppointment.starts_at >= lo, PortalAppointment.starts_at < hi,
                                                      PortalAppointment.status.in_(("confirmed", "completed")))
                      .order_by(PortalAppointment.starts_at, PortalAppointment.id)).all()
    by_doc: dict[int, list] = {}
    for a in rows:
        by_doc.setdefault(a.doctor_id, []).append(a)
    allowed = {d["id"]: d for d in pp.bookable_doctors(db, department_id)} if department_id else None
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({x for a in rows for x in (a.patient_id, a.doctor_id)} or {-1}))).all()}
    columns, totals = [], {"in_progress": 0, "waiting": 0, "holding": 0, "not_arrived": 0}
    for doc_id, appts in by_doc.items():
        if doctor_id and doc_id != doctor_id:
            continue
        if allowed is not None and doc_id not in allowed:
            continue
        q = build_queue(appts, now, grace)
        entries = sorted([e for e in q["entries"] if e["state"] in QUEUE_STATES],
                         key=lambda e: (0 if e["state"] == "in_progress" else 1 if e["state"] in ("waiting", "holding") else 2,
                                        e["position"] or 999, e["start"]))
        items = []
        for e in entries:
            a = e["appointment"]
            if not in_part(minute_of(a.starts_at), part):
                continue
            p = users.get(a.patient_id)
            state = QUEUE_STATES[e["state"]]
            totals[state] += 1
            items.append({"id": a.id, "token_no": a.token_no, "starts_at": iso(a.starts_at), "state": state, "position": e["position"],
                          "grace_ends_at": iso(e["grace"]) if e["state"] == "holding" else None,
                          "patient_name": p.full_name if p else "", "can_check_in": rc.classify(a) == "ok"})
        if part and not items:
            continue
        d = users.get(doc_id)
        avail = av.load(db, doc_id)
        sessions = avail.day(day)[0]
        room = next((s["room_label"] for s in sessions if s["room_label"]), "") or next((a.room_label for a in appts if a.room_label), "")
        columns.append({"doctor": {"id": doc_id, "full_name": d.full_name if d else "", "department": rc.dept_name(db, doc_id), "room_label": room},
                        "now_serving": next((i["token_no"] for i in items if i["state"] == "in_progress"), None), "items": items,
                        "counts": {k: sum(1 for i in items if i["state"] == k) for k in totals}})
    columns.sort(key=lambda c: c["doctor"]["full_name"])
    return {"date": day.isoformat(), "server_now": iso(now), "grace_minutes": grace, "counts": {"doctors": len(columns), **totals}, "columns": columns}
