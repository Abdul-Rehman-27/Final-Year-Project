"""Reception portal R2: walk-in booking, patient search / registration, appointments list + status, all-doctor queue, doctor slots."""
from datetime import datetime, timedelta

from app.db.migrations.v017_reception_desk import upgrade as upgrade_desk
from app.models.portal import PortalAppointment, PortalDoctorSchedule, PortalNotification
from app.services.portal_core import KARACHI
from tests.conftest import _engine

R = "/api/v1/reception"


def day_n(n):
    return (datetime.now(KARACHI) + timedelta(days=n)).date()


def sched(w, doc, day, start="09:00", end="13:00", slot=30, room="Floor 1 · Room 4"):
    w.db.add(PortalDoctorSchedule(doctor_id=doc.id, weekday=day.weekday(), is_active=True, start_time=start, end_time=end,
                                  slot_minutes=slot, room_label=room))
    w.db.commit()


def setup(w):
    rec = w.user("receptionist", name="Maryam Anwar")
    doc = w.doctor(name="Dr. Imran Qureshi", department="General Medicine", specialty="Physician")
    pat = w.user("patient", name="Ayesha Khan")
    pat.phone = "03001234567"; w.db.commit()
    sched(w, doc, day_n(1))
    return rec, doc, pat, w.headers(rec)


def book(w, h, pat, doc, day, time, **kw):
    return w.client.post(f"{R}/appointments", headers=h, json={"patient_id": pat.id, "doctor_id": doc.id, "date": day.isoformat(), "time": time, **kw})


def test_only_receptionist_can_use_desk_apis(world):
    rec, doc, pat, h = setup(world)
    for path in ("/departments", "/doctors", "/patients?q=ay", "/slots", "/appointments", "/queue"):
        assert world.client.get(R + path, headers=world.headers(pat)).status_code == 403
        assert world.client.get(R + path, headers=world.headers(doc)).status_code == 403
        assert world.client.get(R + path, headers=h).status_code == 200


def test_specialities_and_doctors(world):
    rec, doc, pat, h = setup(world)
    other = world.doctor(name="Dr. Hina Raza", department="Dermatology", specialty="Dermatologist")
    sched(world, other, day_n(1))
    deps = world.client.get(f"{R}/departments", headers=h).json()["items"]
    assert [d["name"] for d in deps] == ["Dermatology", "General Medicine"]
    gm = next(d["id"] for d in deps if d["name"] == "General Medicine")
    assert [d["full_name"] for d in world.client.get(f"{R}/doctors?department_id={gm}", headers=h).json()["items"]] == ["Dr. Imran Qureshi"]
    assert [d["full_name"] for d in world.client.get(f"{R}/doctors?q=hina", headers=h).json()["items"]] == ["Dr. Hina Raza"]


def test_patient_search_and_walkin_registration(world):
    rec, doc, pat, h = setup(world)
    find = lambda q: [p["id"] for p in world.client.get(f"{R}/patients", params={"q": q}, headers=h).json()["items"]]
    assert find("ayesha") == [pat.id] and find("0300123") == [pat.id] and find(f"P-{pat.id:05d}") == [pat.id]
    assert find("a") == []                                    # at least 2 characters
    assert find("Dr. Imran") == []                            # only patients
    r = world.client.post(f"{R}/patients", headers=h, json={"full_name": "  Nida   Farooq ", "phone": "0321 5550000", "gender": "female", "date_of_birth": "1995-04-02"})
    assert r.status_code == 201
    new = r.json()
    assert new["full_name"] == "Nida Farooq" and new["email"] is None and new["age"] and new["patient_no"].startswith("P-")
    assert find("nida") == [new["id"]]
    dup = world.client.post(f"{R}/patients", headers=h, json={"full_name": "Nida Farooq", "phone": "0321 5550000"})
    assert dup.status_code == 409 and dup.json()["detail"] == "PATIENT_EXISTS"
    taken = world.client.post(f"{R}/patients", headers=h, json={"full_name": "Someone", "phone": "03330000000", "email": pat.email})
    assert taken.status_code == 409 and taken.json()["detail"] == "EMAIL_TAKEN"
    bad = world.client.post(f"{R}/patients", headers=h, json={"full_name": "X", "phone": "abc"})
    assert bad.status_code == 422 and bad.json()["detail"] == "VALIDATION_ERROR"


def test_walkin_booking_is_a_normal_confirmed_appointment(world):
    rec, doc, pat, h = setup(world)
    d = day_n(1)
    r = book(world, h, pat, doc, d, "10:00", reason="Fever since 2 days")
    assert r.status_code == 201, r.text
    card = r.json()
    assert card["status"] == "confirmed" and card["source"] == "reception" and card["token_no"].startswith("G-")
    a = world.db.get(PortalAppointment, card["id"]); world.db.refresh(a)
    assert a.booked_by_id == rec.id and a.reason == "Fever since 2 days" and a.room_label == "Floor 1 · Room 4"
    # the patient sees it in their own portal, the slot is now taken for everybody
    mine = world.client.get("/api/v1/patient/appointments", headers=world.headers(pat)).json()["items"]
    assert [x["id"] for x in mine] == [card["id"]]
    board = world.client.get(f"{R}/doctors/{doc.id}/slots?date={d.isoformat()}", headers=h).json()
    assert next(s for s in board["slots"] if s["time"] == "10:00")["state"] == "booked" and board["earliest_free"] == "09:00"
    again = book(world, h, world.user("patient"), doc, d, "10:00")
    assert again.status_code == 409 and again.json()["detail"] == "SLOT_UNAVAILABLE"
    assert book(world, h, pat, doc, d, "08:00").json()["detail"] == "SLOT_UNAVAILABLE"        # outside the doctor's hours
    assert book(world, h, pat, doc, day_n(-1), "10:00").json()["detail"] == "SLOT_IN_PAST"
    late = book(world, h, pat, doc, d, "11:00", check_in_now=True)
    assert late.status_code == 422 and late.json()["detail"] == "CHECK_IN_NOT_TODAY"
    gone = world.client.post(f"{R}/appointments", headers=h, json={"patient_id": doc.id, "doctor_id": doc.id, "date": d.isoformat(), "time": "11:00"})
    assert gone.status_code == 404 and gone.json()["detail"] == "PATIENT_NOT_FOUND"


def test_check_in_now_puts_walkin_in_doctor_queue(world):
    rec, doc, pat, h = setup(world)
    now = datetime.now(KARACHI)
    if now.hour >= 23:      # the slot must still be in the future today
        return
    sched(world, doc, now.date(), start=f"{now.hour + 1:02d}:00", end=f"{now.hour + 1:02d}:30", slot=15)
    r = book(world, h, pat, doc, now.date(), f"{now.hour + 1:02d}:00", check_in_now=True)
    assert r.status_code == 201, r.text
    assert r.json()["checked_in_at"] and r.json()["check_in_method"] == "desk" and r.json()["queue_state"] == "waiting"
    q = world.client.get("/api/v1/doctor/queue", headers=world.headers(doc)).json()
    assert [i["id"] for i in q["items"]] == [r.json()["id"]]
    assert world.db.query(PortalNotification).filter_by(user_id=doc.id, kind="patient_checked_in").count() == 1


def test_appointments_list_tabs_search_and_status_toggle(world):
    rec, doc, pat, h = setup(world)
    p2, p3 = world.user("patient", name="Usman Tariq"), world.user("patient", name="Hira Baig")
    online = world.appt(pat, doc, minutes=60)
    desk = world.appt(p2, doc, minutes=90, source="reception")
    done = world.appt(p3, doc, minutes=-60, visit="completed")
    data = world.client.get(f"{R}/appointments", headers=h).json()
    assert data["counts"] == {"all": 3, "awaiting": 2, "checked_in": 0, "completed": 1}
    by_id = {i["id"]: i for i in data["items"]}
    assert by_id[online.id]["source"] == "online" and by_id[desk.id]["source"] == "desk"
    assert by_id[done.id]["status"] == "completed" and not by_id[done.id]["can_change"] and by_id[online.id]["can_change"]
    assert [i["id"] for i in world.client.get(f"{R}/appointments?q=usman", headers=h).json()["items"]] == [desk.id]
    assert [i["id"] for i in world.client.get(f"{R}/appointments?q={online.token_no}", headers=h).json()["items"]] == [online.id]
    # Booked -> Checked in -> back to Booked
    r = world.client.patch(f"{R}/appointments/{online.id}/status", headers=h, json={"status": "checked_in"})
    assert r.status_code == 200 and r.json()["queue_state"] == "waiting"
    assert world.client.get(f"{R}/appointments?tab=checked_in", headers=h).json()["items"][0]["id"] == online.id
    again = world.client.patch(f"{R}/appointments/{online.id}/status", headers=h, json={"status": "checked_in"})
    assert again.status_code == 409 and again.json()["detail"] == "ALREADY_CHECKED_IN"
    r = world.client.patch(f"{R}/appointments/{online.id}/status", headers=h, json={"status": "booked"})
    assert r.status_code == 200 and r.json()["checked_in_at"] is None
    assert world.client.patch(f"{R}/appointments/{done.id}/status", headers=h, json={"status": "booked"}).json()["detail"] == "INVALID_TRANSITION"
    # once the doctor has called the patient the desk cannot undo the check-in
    world.client.patch(f"{R}/appointments/{online.id}/status", headers=h, json={"status": "checked_in"})
    a = world.db.get(PortalAppointment, online.id); world.db.refresh(a); a.visit_status = "in_progress"; world.db.commit()
    assert world.client.patch(f"{R}/appointments/{online.id}/status", headers=h, json={"status": "booked"}).json()["detail"] == "INVALID_TRANSITION"
    assert world.client.get(f"{R}/appointments", headers=h).json()["counts"]["checked_in"] == 1
    assert world.client.patch(f"{R}/appointments/999999/status", headers=h, json={"status": "booked"}).status_code == 404
    tomorrow = world.client.get(f"{R}/appointments?date={day_n(1).isoformat()}", headers=h).json()
    assert tomorrow["items"] == [] and tomorrow["counts"]["all"] == 0


def test_queue_board_groups_by_doctor_with_filters(world):
    rec, doc, pat, h = setup(world)
    derm = world.doctor(name="Dr. Hina Raza", department="Dermatology")
    p = [world.user("patient", name=f"Patient {i}") for i in range(5)]
    world.appt(p[0], doc, minutes=-30, visit="in_progress", checked=-40, called_at=datetime.now(KARACHI))
    world.appt(p[1], doc, minutes=-10, checked=-15)                     # waiting
    world.appt(p[2], doc, minutes=-2)                                   # holding (inside the grace period)
    world.appt(p[3], doc, minutes=120)                                  # not arrived yet
    world.appt(p[4], derm, minutes=60, checked=-1)                      # waiting for the other doctor
    data = world.client.get(f"{R}/queue", headers=h).json()
    assert data["counts"] == {"doctors": 2, "in_progress": 1, "waiting": 2, "holding": 1, "not_arrived": 1}
    col = next(c for c in data["columns"] if c["doctor"]["id"] == doc.id)
    assert [i["state"] for i in col["items"]] == ["in_progress", "waiting", "holding", "not_arrived"]
    assert col["now_serving"] == col["items"][0]["token_no"] and col["items"][2]["grace_ends_at"]
    assert col["items"][2]["can_check_in"] and not col["items"][1]["can_check_in"]
    only = world.client.get(f"{R}/queue?doctor_id={derm.id}", headers=h).json()
    assert [c["doctor"]["full_name"] for c in only["columns"]] == ["Dr. Hina Raza"]


def test_slots_overview_filters(world):
    rec, doc, pat, h = setup(world)
    derm = world.doctor(name="Dr. Hina Raza", department="Dermatology")
    sched(world, derm, day_n(1), start="14:00", end="16:00")
    d = day_n(1).isoformat()
    data = world.client.get(f"{R}/slots?date={d}", headers=h).json()
    assert [r["full_name"] for r in data["doctors"]] == ["Dr. Imran Qureshi", "Dr. Hina Raza"]   # earliest free first
    first = data["doctors"][0]
    assert first["earliest_free"] == "09:00" and first["slot_minutes"] == 30 and len(first["slots"]) == 8
    assert [r["full_name"] for r in world.client.get(f"{R}/slots?date={d}&part=morning", headers=h).json()["doctors"]] == ["Dr. Imran Qureshi"]
    assert world.client.get(f"{R}/slots?date={d}&part=evening", headers=h).json()["doctors"] == []
    assert [r["full_name"] for r in world.client.get(f"{R}/slots?date={d}&q=imran", headers=h).json()["doctors"]] == ["Dr. Imran Qureshi"]
    assert world.client.get(f"{R}/slots?date=not-a-date", headers=h).status_code == 422


def test_dashboard_counts_desk_bookings(world):
    rec, doc, pat, h = setup(world)
    world.appt(pat, doc, minutes=60, source="reception")
    world.appt(world.user("patient"), doc, minutes=90)
    stats = world.client.get(f"{R}/dashboard", headers=h).json()["stats"]
    assert stats["appointments_today"] == 2 and stats["booked_at_desk"] == 1


def test_migration_is_idempotent(world):
    upgrade_desk(_engine); upgrade_desk(_engine)
