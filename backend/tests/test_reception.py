"""Reception portal R1: login, QR / token / booking-number check-in, dashboard, and the hand-off to doctor + patient modules."""
from datetime import timedelta

from app.db.migrations.v014_reception import upgrade as upgrade_reception
from app.models.portal import PortalAppointment, PortalCheckinScan, PortalNotification
from app.services.portal_core import utcnow
from app.services.reception import parse_code
from tests.conftest import _engine


def setup(world, **kw):
    rec = world.user("receptionist", name="Maryam Anwar")
    doc = world.doctor()
    pat = world.user("patient", name="Ayesha Khan")
    a = world.appt(pat, doc, minutes=30, **kw)
    return rec, doc, pat, a


def qr(a):
    return f"careon:appointment:{a.booking_no}:token:{a.token_no}"


def scan(world, rec, code, method="qr"):
    return world.client.post("/api/v1/reception/check-in/scan", json={"code": code, "method": method}, headers=world.headers(rec))


# ---------- access ----------
def test_receptionist_can_log_in_and_roles_are_separated(world):
    rec, doc, pat, a = setup(world)
    r = world.client.post("/api/v1/auth/login", json={"email": rec.email, "password": "Passw0rd!x", "role": "receptionist"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "receptionist"
    # the role is part of the credential: the same account cannot log in as another role
    assert world.client.post("/api/v1/auth/login", json={"email": rec.email, "password": "Passw0rd!x", "role": "doctor"}).status_code == 401
    for user in (pat, doc, world.user("admin")):
        assert world.client.get("/api/v1/reception/dashboard", headers=world.headers(user)).status_code == 403
    assert world.client.get("/api/v1/reception/dashboard").status_code == 401
    assert world.client.get("/api/v1/reception/dashboard", headers=world.headers(rec)).status_code == 200


def test_receptionist_cannot_use_doctor_or_patient_apis(world):
    rec, doc, pat, a = setup(world)
    h = world.headers(rec)
    assert world.client.get("/api/v1/doctor/queue", headers=h).status_code == 403
    assert world.client.get("/api/v1/patient/appointments", headers=h).status_code == 403


# ---------- code parsing ----------
def test_parse_code():
    assert parse_code("careon:appointment:APT-0007:token:A-07") == {"booking_no": "APT-0007", "token": "A-07"}
    assert parse_code("cityhospital:appointment:APT-0007:token:A-07") == {"booking_no": "APT-0007", "token": "A-07"}   # slips printed before the rename
    assert parse_code(" apt-2040 ") == {"booking_no": "APT-2040", "token": None}
    assert parse_code("apt7") == {"booking_no": "APT-0007", "token": None}
    assert parse_code("a-7") == {"booking_no": None, "token": "A-07"}
    for bad in ("", "hello", "cityhospital:prescription:RX-1", "cityhospital:report:LR-9", "careon:prescription:RX-1", "careon:report:LR-9", "A-", "12345"):
        assert parse_code(bad) is None


# ---------- check-in ----------
def test_qr_check_in_feeds_doctor_queue_patient_lock_and_doctor_bell(world):
    rec, doc, pat, a = setup(world)
    r = scan(world, rec, qr(a))
    body = r.json()
    assert r.status_code == 200 and body["result"] == "checked_in"
    card = body["appointment"]
    assert card["token_no"] == a.token_no and card["queue_state"] == "waiting" and card["queue_position"] == 1
    assert card["patient"]["full_name"] == "Ayesha Khan" and card["doctor"]["full_name"] == "Dr. Sana Malik"
    world.db.expire_all()
    row = world.db.get(PortalAppointment, a.id)
    assert row.checked_in_at and row.checked_in_by_id == rec.id and row.check_in_method == "qr"
    # doctor module sees the patient as waiting
    q = world.client.get("/api/v1/doctor/queue", headers=world.headers(doc)).json()
    assert [i["queue_state"] for i in q["items"]] == ["waiting"] and q["counts"]["waiting"] == 1
    # the doctor cannot check the same patient in again
    d = world.client.post(f"/api/v1/doctor/appointments/{a.id}/check-in", headers=world.headers(doc))
    assert d.status_code == 409 and d.json()["detail"] == "ALREADY_CHECKED_IN"
    # patient module: appointment is now locked
    mine = world.client.get("/api/v1/patient/appointments", headers=world.headers(pat)).json()
    item = (mine["items"] if isinstance(mine, dict) else mine)[0]
    assert item["can_edit"] is False and item["can_cancel"] is False
    # doctor notification
    n = world.db.query(PortalNotification).filter_by(user_id=doc.id, kind="patient_checked_in").one()
    assert n.data["appointment_id"] == a.id


def test_doctor_can_start_visit_after_reception_check_in(world):
    rec, doc, pat, a = setup(world)
    scan(world, rec, qr(a))
    r = world.client.patch(f"/api/v1/doctor/appointments/{a.id}/visit-status", json={"visit_status": "in_progress"}, headers=world.headers(doc))
    assert r.status_code == 200 and r.json()["visit_status"] == "in_progress"


def test_manual_token_and_booking_number(world):
    rec, doc, pat, a = setup(world)
    assert scan(world, rec, a.token_no.lower().replace("-", ""), "manual").json()["result"] == "checked_in"
    pat2 = world.user("patient"); b = world.appt(pat2, doc, minutes=60)
    assert scan(world, rec, b.booking_no.lower(), "manual").json()["result"] == "checked_in"


def test_already_checked_in_does_not_change_anything(world):
    rec, doc, pat, a = setup(world, checked=-1)
    world.db.expire_all(); before = world.db.get(PortalAppointment, a.id).checked_in_at
    body = scan(world, rec, qr(a)).json()
    assert body["result"] == "already_checked_in" and body["appointment"]["checked_in_at"]
    world.db.expire_all(); assert world.db.get(PortalAppointment, a.id).checked_in_at == before
    assert world.db.query(PortalNotification).filter_by(kind="patient_checked_in").count() == 0


def test_not_recognised(world):
    rec, doc, pat, a = setup(world)
    for code in ("cityhospital:prescription:RX-0001", "garbage", "APT-9999", "Z-99"):
        assert scan(world, rec, code).json()["result"] == "not_recognised"
    assert world.client.post("/api/v1/reception/check-in/scan", json={"code": ""}, headers=world.headers(rec)).status_code == 422
    assert world.client.post("/api/v1/reception/check-in/scan", json={"code": "x" * 201}, headers=world.headers(rec)).json()["detail"] == "VALIDATION_ERROR"


def test_other_day_cancelled_and_pending_cannot_be_checked_in(world):
    rec, doc, pat, a = setup(world)
    tomorrow = world.appt(pat, doc, days=1, minutes=300)
    assert scan(world, rec, tomorrow.booking_no).json()["result"] == "not_today"
    cancelled = world.appt(pat, doc, minutes=90, status="cancelled")
    assert scan(world, rec, cancelled.booking_no).json()["result"] == "cancelled"
    pending = world.appt(pat, doc, minutes=120, status="pending", token=False)
    assert scan(world, rec, pending.booking_no).json()["result"] == "not_checkable"
    world.db.expire_all()
    assert all(world.db.get(PortalAppointment, x.id).checked_in_at is None for x in (tomorrow, cancelled, pending))


def test_bare_token_shared_by_two_doctors_is_ambiguous_and_resolved_by_id(world):
    rec = world.user("receptionist")
    d1, d2 = world.doctor("Dr. One"), world.doctor("Dr. Two")      # same department -> both get A-01 today
    p1, p2 = world.user("patient", name="P One"), world.user("patient", name="P Two")
    a1, a2 = world.appt(p1, d1, minutes=20), world.appt(p2, d2, minutes=20)
    assert a1.token_no == a2.token_no
    body = scan(world, rec, a1.token_no, "manual").json()
    assert body["result"] == "ambiguous" and {c["doctor"]["full_name"] for c in body["candidates"]} == {"Dr. One", "Dr. Two"}
    world.db.expire_all(); assert world.db.get(PortalAppointment, a1.id).checked_in_at is None
    r = world.client.post(f"/api/v1/reception/appointments/{a2.id}/check-in?method=manual", headers=world.headers(rec))
    assert r.status_code == 200 and r.json()["patient"]["full_name"] == "P Two"
    # the QR carries the booking number, so it is never ambiguous
    assert scan(world, rec, qr(a1)).json()["result"] == "checked_in"


def test_old_qr_after_move_still_resolves_and_flags_token_change(world):
    rec, doc, pat, a = setup(world)
    old = f"cityhospital:appointment:{a.booking_no}:token:Z-77"
    body = scan(world, rec, old).json()
    assert body["result"] == "checked_in" and body["token_changed"] is True


def test_check_in_by_id_errors(world):
    rec, doc, pat, a = setup(world)
    h = world.headers(rec); url = lambda i: f"/api/v1/reception/appointments/{i}/check-in"
    assert world.client.post(url(99999), headers=h).status_code == 404
    assert world.client.post(url(a.id), headers=h).status_code == 200
    r = world.client.post(url(a.id), headers=h)
    assert r.status_code == 409 and r.json()["detail"] == "ALREADY_CHECKED_IN"
    world.db.expire_all(); assert world.db.get(PortalAppointment, a.id).check_in_method == "desk"
    tomorrow = world.appt(pat, doc, days=1, minutes=300)
    assert world.client.post(url(tomorrow.id), headers=h).json()["detail"] == "NOT_TODAY"
    gone = world.appt(pat, doc, minutes=90, status="cancelled")
    assert world.client.post(url(gone.id), headers=h).json()["detail"] == "CANCELLED"


def test_queue_position_follows_existing_queue_rules(world):
    rec, doc, pat, a = setup(world)
    p2 = world.user("patient"); b = world.appt(p2, doc, minutes=45)
    assert scan(world, rec, qr(b)).json()["appointment"]["queue_position"] == 1
    # `a` is booked earlier (+30 min vs +45) and both arrived early, so the existing queue puts `a` first, not the last scan
    assert scan(world, rec, qr(a)).json()["appointment"]["queue_position"] == 1
    q = world.client.get("/api/v1/doctor/queue", headers=world.headers(doc)).json()["items"]
    assert [i["id"] for i in q] == [a.id, b.id]


# ---------- scans + dashboard ----------
def test_recent_scans_include_failures_newest_first(world):
    rec, doc, pat, a = setup(world)
    scan(world, rec, "nonsense"); scan(world, rec, qr(a)); scan(world, rec, qr(a))
    items = world.client.get("/api/v1/reception/scans?limit=10", headers=world.headers(rec)).json()["items"]
    assert [i["result"] for i in items] == ["already_checked_in", "checked_in", "not_recognised"]
    assert items[0]["patient_name"] == "Ayesha Khan" and items[2]["patient_name"] is None
    assert world.db.query(PortalCheckinScan).count() == 3


def test_dashboard_numbers_and_lists(world):
    rec, doc, pat, a = setup(world)
    p2, p3 = world.user("patient", name="Walk In"), world.user("patient", name="Late One")
    b = world.appt(p2, doc, minutes=15, source="reception")
    c = world.appt(p3, doc, minutes=-30, checked=-20)
    world.appt(pat, doc, days=1, minutes=300)              # other day: not counted
    world.appt(pat, doc, minutes=200, status="cancelled")  # cancelled: not counted
    scan(world, rec, qr(a))
    d = world.client.get("/api/v1/reception/dashboard", headers=world.headers(rec)).json()
    s = d["stats"]
    assert s["appointments_today"] == 3 and s["booked_at_desk"] == 1 and s["checked_in"] == 2
    assert s["waiting_now"] == 2 and s["waiting_doctors"] == 1 and s["awaiting_checkin"] == 1
    assert [x["patient_name"] for x in d["awaiting_checkin"]] == ["Walk In"]
    assert d["recent_walkins"][0]["patient_name"] == "Walk In" and d["recent_walkins"][0]["checked_in"] is False
    assert d["last_scans"][0]["patient_name"] == "Ayesha Khan" and d["last_scans"][0]["result"] == "checked_in"
    assert d["doctors"][0]["full_name"] == "Dr. Sana Malik" and d["doctors"][0]["waiting"] == 2


def test_dashboard_check_in_button_updates_dashboard(world):
    rec, doc, pat, a = setup(world)
    h = world.headers(rec)
    assert world.client.get("/api/v1/reception/dashboard", headers=h).json()["stats"]["awaiting_checkin"] == 1
    world.client.post(f"/api/v1/reception/appointments/{a.id}/check-in", headers=h)
    d = world.client.get("/api/v1/reception/dashboard", headers=h).json()
    assert d["stats"]["awaiting_checkin"] == 0 and d["awaiting_checkin"] == [] and d["last_scans"] == []   # desk button is not a QR scan


def test_token_slip_and_profile(world):
    rec, doc, pat, a = setup(world)
    h = world.headers(rec)
    t = world.client.get(f"/api/v1/reception/appointments/{a.id}/token", headers=h).json()
    assert t["token_no"] == a.token_no and t["patient"]["full_name"] == "Ayesha Khan" and "hospital" in t
    assert world.client.get("/api/v1/reception/appointments/99999/token", headers=h).status_code == 404
    assert world.client.get("/api/v1/reception/profile", headers=h).json()["full_name"] == "Maryam Anwar"


def test_migration_is_idempotent():
    upgrade_reception(_engine); upgrade_reception(_engine)


# ---------- phone scanner (USB phone relays QR text to the reception screen) ----------
def test_phone_scanner_relays_codes_to_the_owning_receptionist_only(world):
    rec, doc, pat, a = setup(world)
    other = world.user("receptionist", name="Other Desk")
    c, h = world.client, world.headers(rec)
    s = c.post("/api/v1/reception/phone-scanner/session", headers=h).json()
    assert c.post("/api/v1/reception/phone-scanner/session", headers=h).json() == s       # reused, so a page reload keeps the pairing
    assert c.post("/api/v1/reception/phone-scanner/session", headers=world.headers(other)).json()["id"] != s["id"]
    poll = lambda after=0, headers=h: c.get(f"/api/v1/reception/phone-scanner/session/{s['id']}", params={"after": after}, headers=headers)
    assert poll().json() == {"phone_online": False, "bridge": {"running": False, "adb": False, "phone": "none"}, "codes": [], "last_seq": 0}
    assert c.get(f"/api/v1/phone-scanner/{s['secret']}").json() == {"reception_online": True}
    assert poll().json()["phone_online"] is True
    assert c.post(f"/api/v1/phone-scanner/{s['secret']}/codes", json={"code": qr(a)}).status_code == 200
    got = poll().json()["codes"]
    assert got == [{"seq": 1, "code": qr(a)}]
    assert poll(after=1).json()["codes"] == []                    # acknowledged codes are not sent again
    assert poll(headers=world.headers(other)).status_code == 404  # another receptionist cannot read this pairing
    assert scan(world, rec, got[0]["code"]).json()["result"] == "checked_in"


def test_phone_scanner_rejects_unknown_secret_and_closed_pairing(world):
    rec, *_ = setup(world)
    c, h = world.client, world.headers(rec)
    assert c.get("/api/v1/phone-scanner/not-a-real-secret").status_code == 404
    assert c.post("/api/v1/phone-scanner/not-a-real-secret/codes", json={"code": "A-07"}).status_code == 404
    s = c.post("/api/v1/reception/phone-scanner/session", headers=h).json()
    assert c.delete(f"/api/v1/reception/phone-scanner/session/{s['id']}", headers=h).status_code == 200
    assert c.post(f"/api/v1/phone-scanner/{s['secret']}/codes", json={"code": "A-07"}).status_code == 404
    assert c.post("/api/v1/reception/phone-scanner/session", headers=world.headers(world.user("patient"))).status_code == 403


# ---------- phone bridge (the helper on the reception PC that runs adb) ----------
def test_phone_bridge_is_off_without_token_and_checks_it_with_one(world, monkeypatch):
    from app.core.config import settings
    c = world.client
    monkeypatch.setattr(settings, "PHONE_BRIDGE_TOKEN", "")
    assert c.post("/api/v1/phone-bridge/sync", json={"adb": True, "devices": []}, headers={"X-Bridge-Token": "x"}).status_code == 404
    monkeypatch.setattr(settings, "PHONE_BRIDGE_TOKEN", "secret-token")
    assert c.post("/api/v1/phone-bridge/sync", json={"adb": True, "devices": []}).status_code == 401
    assert c.post("/api/v1/phone-bridge/sync", json={"adb": True, "devices": []}, headers={"X-Bridge-Token": "wrong"}).status_code == 401
    assert c.post("/api/v1/phone-bridge/sync", json={"adb": True, "devices": []}, headers={"X-Bridge-Token": "secret-token"}).status_code == 200


def test_phone_bridge_reports_state_hands_out_pairings_and_launch_requests(world, monkeypatch):
    from app.core.config import settings
    from app.services.phone_scanner import hub
    monkeypatch.setattr(hub, "_bridge_seen", 0.0)                       # the hub is a process-wide singleton: start from "no helper yet"
    monkeypatch.setattr(hub, "_bridge", {"adb": False, "devices": []})
    monkeypatch.setattr(hub, "_by_id", {})
    monkeypatch.setattr(hub, "_by_secret", {})
    monkeypatch.setattr(settings, "PHONE_BRIDGE_TOKEN", "tok")
    rec, *_ = setup(world)
    c, h, bh = world.client, world.headers(rec), {"X-Bridge-Token": "tok"}
    sync = lambda adb=True, devices=(): c.post("/api/v1/phone-bridge/sync", json={"adb": adb, "devices": list(devices)}, headers=bh).json()
    s = c.post("/api/v1/reception/phone-scanner/session", headers=h).json()
    poll = lambda: c.get(f"/api/v1/reception/phone-scanner/session/{s['id']}", headers=h).json()
    assert poll()["bridge"] == {"running": False, "adb": False, "phone": "none"}           # no helper has reported yet
    poll()
    out = sync(devices=[{"serial": "ABC", "state": "unauthorized", "model": "Pixel"}])
    assert out["sessions"] == [{"id": s["id"], "secret": s["secret"], "launch": False, "phone_online": False}]
    assert poll()["bridge"] == {"running": True, "adb": True, "phone": "unauthorized"}
    sync(devices=[{"serial": "ABC", "state": "device", "model": "Pixel"}])
    assert poll()["bridge"]["phone"] == "ready"
    sync(adb=False)
    assert poll()["bridge"] == {"running": True, "adb": False, "phone": "none"}
    # "Open on phone": only the owner can ask; the helper sees the flag until it confirms
    other = world.user("receptionist", name="Other Desk")
    assert c.post(f"/api/v1/reception/phone-scanner/session/{s['id']}/launch", headers=world.headers(other)).status_code == 404
    assert c.post(f"/api/v1/reception/phone-scanner/session/{s['id']}/launch", headers=h).status_code == 200
    assert sync()["sessions"][0]["launch"] is True
    assert c.post("/api/v1/phone-bridge/launched", json={"id": s["id"]}, headers=bh).status_code == 200
    assert sync()["sessions"][0]["launch"] is False
