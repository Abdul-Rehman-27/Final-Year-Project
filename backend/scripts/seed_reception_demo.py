"""Optional reception-portal demonstration data (never run automatically).

Run from /backend, AFTER `python -m scripts.seed` (and optionally `python -m scripts.seed_doctor_demo`):
    python -m scripts.seed_reception_demo

Creates (idempotent, safe to run twice):
  * three more doctors in their own departments with a Monday-Sunday schedule, so every reception screen has several
    doctors to show (Doctor slots, Patient queue, Book appointment);
  * a few walk-in patients and TODAY'S visits for those doctors around "now": one in progress, some waiting
    (checked in), some not arrived yet, and two of them booked at the desk (source = reception).
Past / in-progress visits are written directly (the booking service refuses past times), with the same fields the
real workflow produces (booking number, token, status, check-in time).
"""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.admin import AdminDepartment, AdminStaffProfile
from app.models.portal import PortalAppointment, PortalDoctorSchedule
from app.models.user import User
from app.services.portal_core import KARACHI, assign_token

DOCTORS = [  # name, email, department, specialty, room, slot minutes
    ("Dr. Sana Malik", "sana.malik@cityhospital.pk", "Cardiology", "Cardiologist", "Floor 2 · Room 12", 30),
    ("Dr. Hina Raza", "hina.raza@cityhospital.pk", "Dermatology", "Dermatologist", "Floor 3 · Room 21", 30),
    ("Dr. Bilal Hussain", "bilal.hussain@cityhospital.pk", "Orthopedics", "Orthopedic surgeon", "Floor 1 · Room 8", 30),
]
PATIENTS = [("Hira Baig", "03011112222", "female", 1994), ("Adnan Shah", "03022223333", "male", 1981),
            ("Faisal Mehmood", "03033334444", "male", 1976), ("Nida Javed", "03044445555", "female", 1999),
            ("Rabia Noor", "03055556666", "female", 1988), ("Sara Bukhari", "03066667777", "female", 1992)]
# (doctor index, patient index, minutes from now, state, booked at desk)
VISITS = [(0, 0, -40, "in_progress", False), (0, 1, -10, "waiting", True), (0, 2, 45, "later", False),
          (1, 3, -25, "in_progress", False), (1, 4, 5, "waiting", True), (1, 5, 75, "later", False),
          (2, 1, 30, "later", False), (2, 3, 105, "later", False)]


def _department(db, name):
    dep = db.scalar(select(AdminDepartment).where(AdminDepartment.name == name))
    if not dep:
        dep = AdminDepartment(name=name, name_key=name.lower(), description="")
        db.add(dep); db.flush()
    return dep


def seed(db) -> dict:
    created = {"doctors": 0, "patients": 0, "visits": 0}
    docs = []
    for name, email, dep_name, specialty, room, slot in DOCTORS:
        doc = db.scalar(select(User).where(User.email == email, User.role == "doctor"))
        if not doc:
            doc = User(full_name=name, email=email, password_hash=hash_password(settings.SEED_DOCTOR_PASSWORD), role="doctor")
            db.add(doc); db.flush(); created["doctors"] += 1
        if not db.get(AdminStaffProfile, doc.id):
            db.add(AdminStaffProfile(user_id=doc.id, department_id=_department(db, dep_name).id, specialty=specialty))
        for wd in range(7):
            if not db.get(PortalDoctorSchedule, (doc.id, wd)):
                db.add(PortalDoctorSchedule(doctor_id=doc.id, weekday=wd, is_active=True, start_time="08:00", end_time="20:00",
                                            slot_minutes=slot, room_label=room))
        docs.append((doc, room))
    pats = []
    for name, phone, gender, year in PATIENTS:
        email = name.lower().replace(" ", ".") + "@example.com"
        p = db.scalar(select(User).where(User.email == email, User.role == "patient"))
        if not p:
            p = User(full_name=name, email=email, password_hash=hash_password(settings.SEED_DEMO_PATIENT_PASSWORD), role="patient",
                     phone=phone, gender=gender, date_of_birth=date(year, 3, 15))
            db.add(p); db.flush(); created["patients"] += 1
        pats.append(p)
    db.commit()

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    today = now.astimezone(KARACHI).date()
    for di, pi, minutes, state, desk in VISITS:
        doc, room = docs[di]
        lo = datetime.combine(today, datetime.min.time(), tzinfo=KARACHI).astimezone(timezone.utc)
        exists = db.scalar(select(PortalAppointment).where(PortalAppointment.doctor_id == doc.id, PortalAppointment.patient_id == pats[pi].id,
                                                          PortalAppointment.starts_at >= lo, PortalAppointment.starts_at < lo + timedelta(days=1)))
        if exists:
            continue
        starts = now + timedelta(minutes=minutes)
        a = PortalAppointment(patient_id=pats[pi].id, doctor_id=doc.id, starts_at=starts, status="confirmed", visit_status="scheduled",
                              room_label=room, duration_minutes=30, source="reception" if desk else "portal",
                              reason="Walk-in at the desk" if desk else None)
        if state in ("waiting", "in_progress"):
            a.checked_in_at = starts - timedelta(minutes=8)
            a.check_in_method = "desk" if desk else "qr"
        if state == "in_progress":
            a.visit_status, a.called_at = "in_progress", starts + timedelta(minutes=2)
        db.add(a); db.flush(); a.booking_no = f"APT-{a.id:04d}"; assign_token(db, a); db.commit()
        created["visits"] += 1
    return created


def main():
    with SessionLocal() as db:
        print("seeded reception demo", seed(db))


if __name__ == "__main__":
    main()
