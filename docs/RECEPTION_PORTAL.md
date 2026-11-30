# Receptionist portal (phase R1: Dashboard + Scan QR check-in)

Route `/receptionist` · API `/api/v1/reception` · role `receptionist` (created by the admin under Admin > Staff, role "Receptionist").

## What exists (R1)
| Screen | Route | State |
|---|---|---|
| Dashboard | `/receptionist` | done, live data, refreshes every 10 s |
| Scan QR check-in | `/receptionist/scan` | done: camera (jsQR) + manual token / booking number, recent scans, print token |
| Book appointment, Appointments, Patient queue, Doctor slots | `/receptionist/{book,appointments,queue,slots}` | sidebar entries + "coming soon" stub (later phases) |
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
4. Walk-in bookings made at the desk must be saved with `source = "reception"` (constant `DESK_SOURCE` in `services/reception.py`); the dashboard counts them as "booked at the desk". Nothing writes that value yet (Book appointment is a later phase).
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
