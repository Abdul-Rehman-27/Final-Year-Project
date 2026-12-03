# Receptionist portal (R1: Dashboard + Scan QR check-in · R2: Book appointment, Appointments, Patient queue, Doctor slots)

Route `/receptionist` · API `/api/v1/reception` · role `receptionist` (created by the admin under Admin > Staff, role "Receptionist").

## What exists (R1)
| Screen | Route | State |
|---|---|---|
| Dashboard | `/receptionist` | done, live data, refreshes every 10 s |
| Scan QR check-in | `/receptionist/scan` | done: camera (jsQR) + manual token / booking number, recent scans, print token |
| Book appointment (walk-in) | `/receptionist/book` | done (R2): patient search / new patient, speciality → doctor → date → free slot, reason, check in now / later, success card with Print token. Prefill: `?doctor=&date=&time=` |
| Appointments + check-in | `/receptionist/appointments` | done (R2): search, speciality, doctor, date, tabs All / Awaiting / Checked in / Completed, Booked ⇄ Checked in, Desk / Online, Print token |
| Patient queue (all doctors) | `/receptionist/queue` | done (R2): one column per doctor, live every 10 s, filters + state chips, grace countdown, Check in |
| Doctor slots | `/receptionist/slots` | done (R2): every doctor's day with free / booked slots, filters, pick a slot → Book |
| Print token | `/receptionist/print/token?id=` | reuses the patient `TokenPdf` |

## How it plugs into the existing system (nothing existing was changed in behaviour)
* **Check-in = the same field the doctor uses**: `portal_appointments.checked_in_at`. Same rules as `POST /doctor/appointments/{id}/check-in` (today only, status `confirmed`, `visit_status` `scheduled`, not already checked in). So `build_queue` (doctor queue order, grace/holding), the doctor dashboard, the patient lock (`editable()` -> patient can no longer edit/cancel) all work unchanged. Doctor and reception cannot double check-in: the second gets `ALREADY_CHECKED_IN`.
* New columns on `portal_appointments`: `checked_in_by_id`, `check_in_method` (`qr` | `manual` | `desk`). New table `portal_checkin_scans` (every scan, also failed ones). Migration `v014_reception.py`, idempotent, wired in `main.py`.
* The doctor gets a bell notification `patient_checked_in` (`data.appointment_id` -> opens `/doctor/queue/{id}`).
* Login: `receptionist` added to the login / password-reset role list and to the login role selector. Audit log writes `receptionist_login`.
* QR value is the one the token slip already prints: `cityhospital:appointment:APT-0007:token:A-07`. The booking number is authoritative.

## API
`GET /reception/profile · /hospital-info · /dashboard · /scans?limit= · /appointments/{id}/token`
`POST /reception/check-in/scan {code, method: qr|manual}` -> 200 `{result, appointment?, candidates?, token_changed?, scan}`
result = `checked_in | already_checked_in | not_recognised | not_today | cancelled | not_checkable | ambiguous`
`POST /reception/appointments/{id}/check-in?method=desk|manual` -> card, or 409 `ALREADY_CHECKED_IN | NOT_TODAY | CANCELLED | INVALID_TRANSITION`, 404 `NOT_FOUND`.

## Decisions I made (please confirm or correct)
1. Reception check-in is allowed any time on the appointment's day (also hours early), exactly like the doctor's check-in; the dashboard "In 2h 18m" list relies on this.
2. A bare token (`A-07`) is only unique per doctor and day, so two doctors of one department can share it. The screen then lists the matches and the receptionist picks one (`ambiguous`). Booking numbers and the QR are never ambiguous.
3. If a QR is older than the appointment (moved to another day / doctor => new token) it still checks in by booking number and shows "print a new token".
4. Walk-in bookings made at the desk are saved with `source = "reception"` (constant `DESK_SOURCE` in `services/reception.py`) and `booked_by_id` = the receptionist (R2); the dashboard counts them as "booked at the desk".
5. "On duty" = the doctor has a session today and now is inside it. Doctors with no session and no appointments today are not listed.
6. Admin role-permission matrix is not enforced (README: not enforced for any staff screen); access is by role only.
7. Demo account (seed): `maryam.anwar@cityhospital.pk` / `Reception@12345` (`SEED_RECEPTIONIST_*` in settings).

## Tests
`backend/tests/test_reception.py` (18 tests): access/roles, code parsing, QR/manual/booking check-in, queue + doctor + patient + notification hand-off, already/not recognised/other day/cancelled/pending, ambiguous token, moved-QR, dashboard numbers, scans list, token slip, migration idempotent.

## Verification (30 Nov 2026)
* Backend: full suite 271 passed (253 existing + 18 new). Frontend: `npm test` 51 passed, `npm run build` ok.
* Real browser run (headless Chromium + live API + seeded DB): receptionist login, dashboard, dashboard Check-in button, manual token / booking number, "already checked in", "not recognised", and **QR decoded from a camera stream** (jsQR) checking the patient in without typing.
* Not tested: a physical phone/desktop camera, Urdu/RTL screenshots, the print-token page in a real printer dialog, Docker build.


## Scan with a phone over USB
Scan QR > "Phone (USB cable)". One-time on the phone: Settings > Developer options > USB debugging. Then just plug the phone in: the helper (`tools/phone_bridge.py`, started by `start.sh`) sets up `adb reverse` and opens the scanner page on the phone. The screen shows what is missing (helper off, no phone, "Allow USB debugging" not tapped). Android only. Manual fallback: the command and link under "Manual setup" on the same screen.


## Phase R2 (2 Dec 2026): desk booking, appointments, all-doctor queue, doctor slots
Service `backend/app/services/reception_desk.py` (the R1 service is unchanged). It reuses the existing booking engine
(`patient_portal.book` / `validate_slot`), doctor availability (`availability`), tokens (`assign_token`) and the queue (`build_queue`),
so a desk booking is a normal confirmed appointment: the doctor queue, the patient portal and the dashboard see it like an online one.

### API (all under `/api/v1/reception`, role `receptionist`)
| Method | Path | What |
|---|---|---|
| GET | `/departments` | specialities with at least one bookable doctor |
| GET | `/doctors?department_id=&q=` | bookable doctors |
| GET | `/patients?q=` | patient search by name, phone, e-mail or patient number `P-00012` (min 2 chars) |
| POST | `/patients` | register a walk-in `{full_name, phone, gender?, date_of_birth?, email?}` → 201; 409 `PATIENT_EXISTS` / `EMAIL_TAKEN` |
| GET | `/doctors/{id}/slots?date=` | the doctor's whole day: `slots[{time, slot_minutes, room_label, state: free\|booked\|past\|closed}]`, `earliest_free` |
| GET | `/slots?date=&department_id=&q=&part=morning\|afternoon\|evening` | Doctor slots screen (all doctors) |
| POST | `/appointments` | book `{patient_id, doctor_id, date, time, reason, check_in_now}` → 201 card. Same rules as online: `SLOT_UNAVAILABLE`, `SLOT_IN_PAST`, `PATIENT_OVERLAP`, `DOCTOR_LIMIT_REACHED`, `TOO_FAR_AHEAD`; `CHECK_IN_NOT_TODAY`, `PATIENT_NOT_FOUND` |
| GET | `/appointments?date=&q=&department_id=&doctor_id=&tab=all\|awaiting\|checked_in\|completed` | list + tab counts; status = booked / pending / checked_in / in_progress / completed / incomplete / cancelled; source desk / online |
| PATCH | `/appointments/{id}/status` `{status: booked\|checked_in}` | check in, or undo a check-in made by mistake (only today, before the doctor calls the patient) |
| GET | `/queue?date=&department_id=&doctor_id=&part=` | one column per doctor: in_progress / waiting / holding (with `grace_ends_at`) / not_arrived |

### Database (PostgreSQL)
* Migration `v017_reception_desk.py` (idempotent, wired in `main.py`): `portal_appointments.booked_by_id INTEGER` + index on `source`.
* Walk-in patients are normal `users` rows (role `patient`, `phone` filled). Without an e-mail a placeholder `walkin-…@walkin.cityhospital.local`
  is stored and never shown; the patient can get a real login later.

### Fixed on the way
* `config.py` had no `PHONE_BRIDGE_TOKEN` and `router.py` did not include the `phone_bridge` router, so the USB phone helper always failed (2 tests failed).
* The receptionist demo account was documented but not created: `scripts/seed.py` now creates it (`SEED_RECEPTIONIST_*` in settings, `Role.RECEPTIONIST`).

### Demo data
`python -m scripts.seed_reception_demo` (after `scripts.seed`): 3 more doctors (Cardiology, Dermatology, Orthopedics) with a full week,
6 patients and today's visits (in progress, waiting, not arrived, 2 desk bookings). Idempotent.

### Tests / verification (2 Dec 2026)
* `backend/tests/test_reception_desk.py` (11 tests). Full suite on SQLite: 287 passed. Reception + booking + queue tests also run on PostgreSQL 16: 42 passed.
* Real run: API on a fresh PostgreSQL database (`scripts.seed` → uvicorn → `scripts.seed_reception_demo`) + the built frontend in headless Chromium:
  all six screens, booking from Doctor slots (prefill), new-patient registration, duplicate-patient error, Booked → Checked in, queue Check in.
