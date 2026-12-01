# Medical assistant redesign - progress

Search the code for `NEW:` / `reply_to` to find the edits.

## Step 1 - chat window (DONE)
Assistant frontend (`medical-assistant/frontend/src`)
- `App.jsx` split: `components/{StandaloneChat,SummaryView,NavButton,Glyph,EmbeddedChat,EmbeddedMessage,HistoryList,ConnectedPill,ClarifyChip,ReplyChip}.jsx`, `hooks/{useChat,useModelStatus}.js`, `lib/{api,i18n,language}.js`.
- Embedded mode (`?embed=cityhospital`) draws only the history card + chat card. Standalone page unchanged.
- `StructuredReply.jsx`: props `bare`, `hideFollowUp` (follow-up question is the dashed clarify chip). Full redesign is step 2.
- Small EN/Urdu dictionary in `lib/i18n.js` (Urdu wording is a draft: please review).
Assistant backend: `reply_to` column on messages (`db.py`), accepted/saved/returned in `api.py`, passed to the model as a system note.
Portal: `PatientChat.jsx`, `PatientLayout.jsx`, `i18n/en.js` + `ur.js`, `reply_to` on `ChatMessage`, migration `v010_chat_reply_to.py`.

## Owner decisions received (2026-11-28)
- Reply chip: approved as built.
- New chat: server conversation only on first message: approved as built.
- Language: NO switching for the chatbot. Detect every message (Urdu / Roman Urdu / English / mixed), reply in the same style, keep context. Layout stays English + LTR. EN | اردو toggle REMOVED from the portal.
- Edit/cancel allowed ANY time before check-in (backend already does this; ignore the "2 hours" line).
- Steps 2, 3, 4 approved in order; tests, README, handoff file and checkpoint zip after each step.

## Step 1 follow-up: iframe height (DONE, verified in browser, 2026-11-28)
- `frontend/src/pages/dashboards/PatientChat.jsx`: removed `h-[calc(100vh-216px)]`. The frame height is now measured: viewport height (visualViewport when present) - frame top - the page's bottom padding. Re-measured on resize, orientation change, visual-viewport change and when the page header changes size.
- Minimum height 480px (`MIN_FRAME_HEIGHT`). Below that the page scrolls instead of squashing the chat.
- Checked with Playwright (`e2e/assistant_height_check.py`) against the real portal + assistant dev servers (API mocked):
  - desktop 1440x900, tablet 820x1180, mobile 390x844: page overflow 0px, chat scrolls inside the frame, no double scrollbar.
  - short screens (1280x640, phone landscape 844x390): hit the 480px minimum, so the page scrolls there.
- Tests: portal `npm test` 38 pass; both `vite build` OK; assistant backend `pytest` 6 pass.
- Test fixes (test code only, no app change): `tests/test_send_message.py` fake model now accepts the `provider/model` options the route already passes, and the history test ignores the trailing system notes. Before this, 3 of 6 failed.

## Owner answers (2026-11-28, second round)
1. Show percentages as bars. 2. Banner shows hospital number + 1122. 3. Mixed Urdu/English: whichever dominates. 4. EN | اردو stays removed. 5. Step 2 follows the mockup; doctor card + slot chips need the connector/booking, so they are steps 3 and 4.

## Step 2 - DONE (browser-checked, 2026-11-28)
- Backend `api.py`: prompt asks for `possible_causes: [{name, percent}]` and forbids phone numbers; `clean_causes` validates (clamp 0-100, scale if total > 100, old strings kept with percent null); `structured_to_text` shows "Name (58%)".
- Language: `language_of` counts words (Urdu script / Latin / Roman Urdu list, ~150 words), dominant style wins; `language_is_unclear` + `detect_language` ask the model only for close calls and fall back to the word counts on any failure. New `tests/test_language.py`.
- Frontend `StructuredReply.jsx` (`bare` mode): coloured banner (red / amber / green) with level + reason + call line, "POSSIBLE CAUSES" bars with %, then condition/symptoms/tips in larger text. Clarify chip unchanged. Standalone page still uses the old compact card (cause objects shown as "Name (58%)").
- `lib/api.js` `fetchHospitalContact()` reads `/patient/hospital` through the portal token; `EmbeddedChat` -> `EmbeddedMessage` -> `StructuredReply` pass `contact`.
- Checks: `e2e/assistant_reply_card_check.py` (7 checks pass), backend pytest 11 pass, portal 38 pass, both builds OK.
- NOT done in step 2 (needs your input / later steps):
  - Model INTENT classifier (symptoms / doctor / booking / record / hospital info): not built. Its only job is routing to the connector, so it moves to step 3, where the routing exists. Language detection already has its model fallback.
  - Doctor card ("Book now") and slot chips from the mockup: steps 3 and 4.
- Added by me, easy to remove: the small "Rough estimates only, not a diagnosis." note under the bars (labels.estimate in `StructuredReply.jsx`).
- Urdu / Roman Urdu wording of the banner call line and estimate note is a draft: please have a native speaker review.

## Owner decisions for step 3 (2026-11-28)
Connector = assistant reads the portal database by SQL (copies slot rules). Doctor card + slot chips show REAL data but "Book now" / slot chips are DISABLED until step 4. The assistant's own local booking stays (do NOT remove).

## Step 3 - DONE (needs one real-data check)
Backend DONE (19 backend tests pass):
- `app/hospital_connector.py` (read-only SQL): `hospital()`, `doctors()` (active, has department + schedule), `slots(doctor, day, patient)`, `next_slots(...)`. Schedule/slot rules are COPIED from the portal (`services/availability.py`, `services/patient_portal.py`): weekly sessions + breaks, leave / custom_hours / extra_session exceptions, past slots hidden, booked slots hidden (cancelled free them), 30-day window, patient's own overlapping bookings hidden. Karachi time.
- DB URL: new setting `HOSPITAL_DATABASE_URL` (falls back to `SUMMARIZER_DATABASE_URL`, then `MEDICAL_ASSISTANT_DATABASE_URL`). Empty = connector off = old behaviour exactly.
- `api.py`: `connector_reply()` runs before the old data path. Rules route doctor / availability / hospital-info questions; a small model classifier (`classify_intent`) only runs for messages no rule places (and not symptoms / record questions). Any error or no match falls back to the old flow. Pending local booking confirmations ("yes"/"no") never go to the connector.
- New structured reply types: `{"type":"doctors","doctors":[{id,name,department,specialty,date,slots[],room}],"booking_enabled":false}` and `{"type":"hospital","hospital":{name,address,phone,email,open_hours,emergency_number}}`. The plain text answer is saved too.
- Tests: `test_hospital_connector.py` (3), `test_connector_chat.py` (5, includes "local booking still works").
Frontend DONE: `components/DoctorCards.jsx` (doctor card with initials, "Next slot Mon 30 Nov 10:00", disabled "Book now", disabled slot chips, room, note that booking is coming; `HospitalCard`), used by `EmbeddedMessage.jsx`; strings in `lib/i18n.js` (Urdu wording is a draft). Browser-checked with `e2e/assistant_doctor_cards_check.py` (7 checks pass).
Final: backend pytest 19 pass, portal 38 pass, both builds OK.
NOT checked: against a real portal Postgres database (only a SQLite stand-in with the same columns). Please try it once with real data.

## Owner decisions for step 4 (2026-11-28)
Portal does the real writes (existing `/patient/appointments` endpoints, patient taken from the portal session). Token stays inside the iframe as today (chat + hospital phone), booking itself goes through a portal bridge. Typed booking: chat asks yes/no in text, "yes" books via the portal (local test booking is switched off only while the hospital connection + portal bridge are on). Reschedule / cancel: only when the patient types it; chat asks which appointment, then confirms.

## Step 4 - DONE (browser-checked, 2026-11-28)
Flow: patient types -> assistant (`app/portal_flow.py`) asks yes/no in text -> "yes" returns a `portal_action` -> embedded chat asks the portal page by `postMessage` -> portal page calls its OWN `/patient/appointments` endpoints with the signed-in session (all rules applied by the hospital backend) -> chat reports the outcome -> portal relay reads the appointment (token etc.) from its own DB -> assistant words it in the patient's language and shows an appointment card.
Backend (assistant): `portal_flow.py` (new), `api.py` (`portal_bridge` field, flow before old connector path, `POST /chat/sessions/{id}/action-result`, local test booking off while portal is on, doctor cards `booking_enabled` = portal on), `hospital_connector.py` (`appointments()`, `ignore_appointment_id`).
Backend (portal): `routes/chatbot.py` (sends `portal_bridge: true`; new `POST /chat/sessions/{id}/action-result`), `schemas/chatbot.py` (`ActionResultIn`: only action id, ok, appointment id, code).
Frontend (portal): `utils/assistantBridge.js` (validates request, runs book / reschedule / cancel through `patientPortalService`, request id handled once), `PatientChat.jsx` (message handler).
Frontend (assistant): `lib/portalBridge.js`, `hooks/useChat.js` (runs an action only from a reply that just arrived, never from history; 30 s timeout), `DoctorCards.jsx` (slot chips + Book now enabled when `booking_enabled`; `AppointmentCard`), `EmbeddedMessage.jsx`, `EmbeddedChat.jsx`, `lib/i18n.js`.
Behaviour notes:
- Booking by text needs a doctor NAME. Specialty only (e.g. "book a cardiologist") still shows doctor cards (existing behaviour, existing test unchanged). Chip / Book now sends "Book {doctor} on {date} at {time}" and then asks yes / no.
- Reschedule keeps the same doctor (you did not ask for doctor change). Cancel / reschedule offer only editable appointments (active, scheduled, not checked in, not before today).
- Failures show the real portal code plus a readable reason; taken-slot failures also show free times. No answer within 30 s -> "check My appointments before trying again" (avoids double booking).
- Token: still passed into the iframe as before (your choice). Booking itself never uses it from the assistant side.
- Added by me beyond your list (easy to remove): the "Book now" / slot chips are enabled (Step 3 said they would be in step 4); `action_id` single-use check; portal re-reads the appointment from the DB for the card.
Tests: assistant pytest 30 pass (`test_portal_flow.py` 10 new), portal backend pytest 210 pass (`test_chat_actions.py` 5 new), portal `npm test` 43 pass (`assistantBridge.test.mjs` 5 new), both `vite build` OK.
Browser: `e2e/assistant_booking_check.py` (8 checks pass: chip -> yes/no -> portal booking with its own token and only doctor/date/time -> token A025 shown -> refusal code shown -> history reopen does not rebook). Older `assistant_doctor_cards_check.py` (7) and `assistant_reply_card_check.py` (7) still pass. Run all three with both vite dev servers up (5173 portal, 5174 assistant, started with `--host localhost`).
NOT checked:
- Against a real portal Postgres database and the real running portal backend + assistant together (browser check mocks the API; backend tests use SQLite stand-ins). Please try one real booking, one reschedule, one cancel.
- Urdu / Roman Urdu wording of every new message (`TEXT` in `portal_flow.py`, `i18n.js`) is a draft for native-speaker review.
- Reschedule by typed text understands dates like "2026-12-01", "Dec 1", "tomorrow", weekday names and times like "10:30" / "10am"; "10 baje" and other free-form Urdu times are not parsed (the chat asks again).
Possible next questions for you: allow changing the doctor when rescheduling? add yes / no buttons under the confirmation?

---
# Step 5 - chatbot booking rules + ChatGPT-style UI (started 2026-11-28, second session)

## Owner requirements (verbatim intent)
1. Typed booking with doctor + time -> book immediately, NO yes/no. Show the token card WITH a Print button (same token page as the Appointments screen: `/patient/print/token?id=`).
2. Doctor or time unclear -> ask (doctor cards + free time chips).
3. "Cancel all" -> confirm first. Single cancel with clear details -> cancel at once, no confirmation. Unclear -> show appointment CARDS to click (no typing numbers).
4. RULE (portal Appointments screen AND chatbot, same backend rule): one patient may have at most 3 active appointments with the SAME doctor inside any 12-hour span; must cancel one to book another.
   - Owner answers: REPLACES the old "max 3 upcoming in total" rule; window = appointment times (any 12-hour span).
   - Boundary choice (mine, easy to change): two appointments exactly 12h apart count as inside the same span (`DOCTOR_WINDOW_HOURS`, `<=`). Only pending/confirmed count.
5. UI like ChatGPT/Claude: wide message cards, history sidebar INSIDE the chat (app sidebar untouched), rename + delete chat.

## Plan / status (tick when done)
- [x] Portal backend: per-doctor 12h rule in `services/patient_portal.py` (book + reschedule), code `DOCTOR_LIMIT_REACHED`, tests updated
- [x] Portal frontend: message text for `DOCTOR_LIMIT_REACHED` (en + ur), screen shows it
- [x] Portal backend: chat `PATCH` (rename) + `DELETE` (soft delete, keeps admin usage stats) + migration v011
- [x] Assistant backend: rename/delete endpoints; `portal_flow.py` rewrite (direct book, cancel-all confirm, clear single cancel, pick cards, limit reason)
- [x] Bridge: `cancel_all` action (portal `assistantBridge.js`, assistant `portalBridge.js`, `ActionResultIn`)
- [x] Assistant frontend: new layout (sidebar + wide chat + composer), rename/delete, token card + Print, pick cards, cancel-all card
- [x] Tests, builds, zip (checkpoint-10)

## Done so far in step 5 (backend + bridge, all tested)
- Portal `services/patient_portal.py`: `doctor_window_full()` (sliding window of 4 visits, <= 12 h), used by `book()` and patient `reschedule()`; code `DOCTOR_LIMIT_REACHED` (409). Old `MAX_UPCOMING_ACTIVE` / `BOOKING_LIMIT_REACHED` removed. Doctor-proposed move acceptance is NOT blocked (as before). Tests: `test_booking_rules.py` (2 new), `test_availability.py`, `test_followups.py` updated. Portal backend subset 64 pass + `test_chat_actions.py` 7 pass.
- Portal chat: `PATCH /chat/sessions/{id}` (rename), `DELETE /chat/sessions/{id}` (soft delete: messages erased, row kept hidden so admin usage totals stay), migration `v011_chat_deleted_at.py`, `ActionResultIn` gets `appointment_ids` + `failed` (cancel-all relay reads only this patient's appointments).
- Portal frontend: `DOCTOR_LIMIT_REACHED` text (patient + doctor, EN/UR), `assistantBridge.js` `cancel_all` (one request per appointment, partial failures reported). `npm test` 44 pass.
- Assistant `portal_flow.py`: direct booking (doctor + time, time-only = first free day), doctor without time -> asks time (step `book_time`), day only -> free times; cancel clear -> immediate; unclear -> `appointment_pick` cards; `cancel all` -> `confirm_cancel_all` card then `cancel_all` action; limit failure -> cards of that doctor's appointments to cancel; matcher `match_appointments` (APT no., token, doctor name, date, time; a name/date/time that matches nothing = no guess). Assistant API: `PATCH/DELETE /chat/sessions/{id}`. 36 tests pass.
- Choices I made (tell me if wrong): exactly one cancellable appointment + "cancel my appointment" = cancel at once; reschedule still asks yes/no before moving; "Book now"/slot chip = explicit tap, books at once; typed time without a day = first day that time is free.

## Step 5 - FINISHED (checkpoint-10)
Test totals: portal backend 213 pass, assistant backend 36 pass, portal frontend 44 pass, assistant frontend `vite build` OK. Layout checked in a headless browser with mocked data (desktop + mobile drawer).

### Assistant frontend (medical-assistant/frontend/src)
- `components/EmbeddedChat.jsx` (ChatGPT-style: own history sidebar + wide centred chat column max 920px, empty-state suggestion cards, typing dots, drawer on narrow screens), `Composer.jsx` (auto-growing rounded input, round send / stop button, Enter sends, Shift+Enter = new line), `HistoryList.jsx` (groups Today / Yesterday / Previous 7 days / Older; "..." menu: Rename inline, Delete with confirm), `Icons.jsx` (new), `EmbeddedMessage.jsx` (avatar + wide assistant card), `DoctorCards.jsx` (token card with **Print token** -> opens the portal's `/patient/print/token?id=`; `AppointmentPick`, `CancelAllCard`, `CancelledList`).
- `hooks/useChat.js`: `renameConversation`, `deleteConversation`; the "Working on it" note is replaced by the real outcome; cancel-all result reporting. `lib/portalBridge.js`: `portalUrl()`.
- Portal sidebar / `PatientChat.jsx` frame untouched.

### Things to know / re-check on your machine
- `e2e/assistant_booking_check.py` (and maybe `full_journey_check.py`) still describe the OLD yes/no booking flow and need updating; they need the whole stack running so I could not run them.
- Print button only appears when the chat runs inside the portal iframe (needs `parentOrigin`); it is hidden on the standalone page.
- Portal frontend `npm run build` was not run here (vite not installed in my sandbox); its tests pass.
- Urdu / Roman Urdu wording is now complete (see Step 5b below); a native-speaker read before release is still advisable.
- Existing databases: migration `v011_chat_deleted_at` runs at startup (adds `deleted_at`). Deleted chats keep a hidden row so admin usage totals do not change.
- Rule boundary: visits exactly 12 h apart count as the same span (`DOCTOR_WINDOW_HOURS`, `<=` in `doctor_window_full`). Only pending/confirmed visits count (completed/cancelled do not).
- Doctor-side follow-up booking now returns `DOCTOR_LIMIT_REACHED` (same rule, via `book()`).

### Possible next steps
Update the e2e scripts; show the "same-doctor limit" hint on the Appointments screen before the patient clicks Confirm (today it appears after).

## Step 5b - Urdu / Roman Urdu finished (checkpoint-10, same zip)
- Backend `portal_flow.py`: Urdu plurals (اپائنٹمنٹس / اپائنٹمنٹز) now count as "appointment"; Urdu + Roman Urdu filler words (karein, kar do, کریں, میری ...) are no longer mistaken for a doctor name; a message with an APT reference (card tap) is matched by that reference alone; the chat language is kept when a card is tapped or a confirm button is pressed (also for the "limit" cards). All chat texts exist in English, Urdu and Roman Urdu (`EXTRA`).
- Frontend `lib/i18n.js`: all new labels in Urdu (`ur`) and a new Roman Urdu dictionary (`roman`); `dictionaryFor(language)`. `EmbeddedMessage` renders cards (token card, Print token, Cancel/Move buttons, Yes/No for cancel-all, doctor cards) in the language of each reply; card buttons send Urdu / Roman Urdu messages (`msgCancel`, `msgMove`, confirm buttons). Page chrome (sidebar, composer, suggestions) stays English / LTR by the earlier decision; the Urdu/Roman strings for it exist if you ever want to switch.
- Tests: assistant backend 38 pass (2 new: Urdu cancel-all + card taps; Roman Urdu ask-time, limit cards, card tap, outcome). Checked an Urdu card in a headless browser (right-aligned text, Urdu buttons).

## Step 5c - token slip in chat + Print token fix (checkpoint-10, same zip)
- BUG FIXED: "Print token" opened the login page. Cause: the portal hands the login to a new tab only when the click happens on the portal page itself (`AuthContext` -> `writeHandoff`); a link inside the iframe never triggered it. Now the chat posts `medical-assistant-open-token` (whole-number id only) to the portal page; `PatientChat.jsx` calls `writeHandoff()` then `window.open('/patient/print/token?id=...')`. The token page then prints / saves as PDF exactly like the Appointments screen's Token button.
- Token card in chat redrawn like the printed slip: CityHospital header with teal rule, TOKEN NUMBER + big token + status pill, grey panel (Patient name · age, Booking no, Doctor, Department, Date and time, Room), dashed arrival note, Print token button. Labels exist in English / Urdu / Roman Urdu. QR code is NOT shown in the chat card (it is on the printed page). Hospital address / phone line of the slip is not shown either.
- Portal `action-result` relay now adds the patient (name, age) to the booking data; assistant `portal_flow` passes it to the card.
- Re-check on your machine: Print token must be tried inside the real portal (browser pop-up blockers could block `window.open`; it is opened right after the click, so it should be allowed).

## Step 5d - "ReadTimeout" on a chat message (checkpoint-10, same zip)
- Symptom: after pressing Stop on a long question, the next message failed with "Medical Assistant request failed: ReadTimeout" (portal log: `POST /chat/sessions/4/messages 503`). Model = Groq. Services are up (health 200s). The assistant runs inside the `api` container (port 8010).
- Likely cause (not 100% confirmed - assistant log lines were not in the paste): one message makes several model calls in a row (language, intent, answer), each could wait up to 90 s (Groq) + 120 s (Ollama fallback, which is not running in Docker), while the portal gives up after 120 s. A slow / rate-limited Groq therefore ends as a 503 timeout.
- Changes: `llm.py` Groq wait 90 -> 25 s, Ollama-as-fallback 120 -> 45 s (chosen-on-purpose Ollama and evaluation runs unchanged). Chat shows a plain message ("The assistant took too long to answer...") plus a **Try again** button that resends the last message (EN / UR / Roman).
- If it still happens, send: `sudo docker compose logs api | grep -iE "groq|429|timeout|fallback|error" | tail -60` (rate limit 429 from Groq is the next suspect).

## Step 5e - disease prediction regression + option 2 (checkpoint-10, same zip)
- REPORTED: after the Step 5d change the model stopped predicting disease.
- Checked: (1) my new booking flow does NOT intercept symptom text (same 12 messages, old vs new `portal_flow.handle`: all pass through); (2) the message renderer logic is unchanged for medical replies; (3) the only change on that path was in `llm.py`: Groq wait 90 -> 25 s and local fallback 120 -> 45 s for EVERY call, including the prediction call (up to 2000 tokens of structured JSON from a reasoning model, plus RAG prompt). A slower call (Groq throttling at 8K tokens/min) was cut at 25 s, the local model is not running in Docker, so the chat answered "couldn't generate a reply". This is the most likely cause; I cannot reproduce Groq latency here, so it is not proven.
- FIX: `llm.chat` uses the short waits (25 s / 30 s) only for the tiny language / intent checks (`max_tokens <= 100`); real answers are back to 90 s Groq / 120 s local. Portal waits up to 200 s for a message (was 120 s) so it does not give up before the assistant does.
- Option 2 (fewer model calls): symptom messages already skipped the intent model. New `needs_intent_model()` also skips it for greetings / thanks / one-word chit-chat and for text longer than 400 characters (clinical cases). Rule-first behaviour and language detection are unchanged. Test added (assistant 39 pass).
- Not done (not requested): Groq backup model on 429, friendly "busy, retry in N s" message using Retry-After.

## RAG retrieval upgrade (multilingual-e5-small + ChromaDB)

- Replaced text matching in `medical-assistant/backend/app/rag/retrieve.py` with e5 embeddings + ChromaDB; the old keyword matcher stays as a logged runtime fallback. New: `rag/embedder.py`, `rag/vector_store.py`, `rag/index.py` (`python -m app.rag.index`), `rag/probe.py`. `recommend.py`, `knowledge_base.json`, API, doctor lookup, frontend, booking and admin untouched.
- Tests: assistant backend 49 original pass + 21 new plumbing tests pass; 19 real-model tests skip until the model is installed.
- NOT VERIFIED: semantic retrieval with the genuine model (English/Urdu/Roman Urdu) and the score calibration (`RAG_SCORE_FLOOR`/`RAG_SCORE_CEIL` defaults are a guess). See `medical-assistant/RAG_SETUP.md`.

## Agent plan: Phase 5 (29 Nov 2026, fifth chat)
Done and tested: patient records in the chat (lab / radiology reports with the three lab rules, prescriptions with their numbers, allergies), `lab_report` card with a View report image button, portal bridge message `medical-assistant-open-report`. Phase 4 test failures fixed and the Edit allergies button added. Details in `BACKEND_HANDOFF.md` ("FIFTH CHAT").

## Agent plan: Phase 6, part 1 (record search with isolation) (29 Nov 2026, sixth chat)
Details in `BACKEND_HANDOFF.md` ("SIXTH CHAT"). New: `app/rag/records_store.py`, `app/record_search.py`, `app/record_sync.py`, tools `search_my_records` and `search_doctors` (off by default, `RECORD_SEARCH_ENABLED`), connector `searchable_records` / `verify_records`, 48 tests in `tests/test_record_search.py`. NOT done: removing the old rule chain (the plan requires a clean full run with the agent on first).


## Agent plan: Phase 6b (remove the old chain) (29 Nov 2026, seventh chat)
Done. The old rule chain, `recommend.py` and the `portal_flow` parser are gone; `AGENT_ENABLED` defaults to true (false = triage-only). The two real-Groq spike failures were handled (see `BACKEND_HANDOFF.md`, "SEVENTH CHAT"). Assistant suite 253 pass. The real Groq spike re-run, live e2e and the Urdu review are still open.

## Doctor portal: profile buttons + Add prescription (30 Nov 2026)
- WHY buttons looked like text: Write prescription (appointment page) is disabled unless the visit is `in_progress` (backend `VISIT_NOT_IN_PROGRESS`); the follow-up panel only existed on the appointment page. The patient profile never had either.
- Patient profile (`DoctorPatientProfile.jsx`): Write prescription button (live link when this doctor has an in-progress visit with the patient, otherwise disabled with a hint) and the `FollowupPanel` (live mode only; visit chooser when several eligible visits).
- Prescriptions screen (`DoctorPrescriptions.jsx`): "Add prescription" button -> search patients with an in-progress visit -> inline form (`DoctorWritePrescription` now has `embedded/onSaved/onCancel` props).
- Backend: only added `doctor_id` to each appointment in `GET /doctor/patients/{id}`. No rule changes.
- i18n en + doctorUr keys added. Frontend: vite build OK, 51 tests pass. Backend pytest NOT run (no test env here).

## Admin Knowledge Base: live System status section (30 Nov 2026)
- UI: `components/admin/SystemHealthPanel.jsx` at the top of `AdminKnowledgeBase.jsx`. Four cards (FastAPI server, PostgreSQL, Medical Assistant, Vector DB/ChromaDB) + overall banner, polls every 10 s, Refresh button, 20-check strip, 24 h uptime, last outage. If the portal API itself does not answer, the banner says the backend is down. English + Urdu text (`admin.knowledgeBase.systemHealth`).
- Portal backend: `GET /api/v1/admin/system-health` (admin only, `routes/system_health.py`), `services/system_health.py` (checks: api uptime/version, `SELECT 1` + PostgreSQL version/size/connections, assistant `/api/v1/health`, assistant `/api/v1/health/vector`), table `system_health_checks` (model `models/system_health.py`, migration `v013_system_health`, creates only the new table), background task `monitor_system_health` stores one row per service per minute, keeps 7 days; errors there are logged and never reach other features.
- Assistant: new read-only `GET /api/v1/health/vector` (`app/vector_health.py`): chromadb installed, index folder, collections and vector counts only. Existing `/health` untouched. An older assistant build without it shows the vector card as "Unknown".
- Tests: new `backend/tests/test_system_health.py` (6). Full backend suite 252 pass; frontend 51 pass + vite build OK.
- Not verified here: real Chroma index (chromadb is not installed in my sandbox) and a real PostgreSQL (tests use SQLite; the PostgreSQL-only version/size/connection queries are guarded). Check the page on your machine with Docker running.
- Existing databases: v013 runs at startup automatically.

## Research evaluation: Clinical summarizer connected (30 Nov 2026)
- WHY it showed "-": the portal always saved `summarizer = {None, None, None}` and nothing ever filled it; the summarizer was never run by an evaluation.
- Benchmark tab: new card "Clinical summarizer patients" (`SummarizerPatientsCard.jsx`): tick patients, Select all / Deselect all, search, and a "Number of patients to evaluate" cap (blank = all ticked). The choice lives in `useEvaluation` and is sent with the next run (`patient_ids`, `patient_limit`).
- Portal backend: `GET /admin/evaluation/summarizer-patients`; `POST /admin/evaluation/runs` accepts optional `patient_ids` / `patient_limit` (old calls still work). After the query loop, `run_summarizer_evaluation` summarizes each patient with the run's provider/model and stores per-patient scores in `run.summarizer` (existing JSON column, no migration). One patient failing is recorded and never fails the run; resume skips patients already scored.
- Assistant: new `POST /api/v1/evaluation/summarize-patient` (nothing cached or stored); `summarize_records` got an optional `llm_options` (default None = unchanged doctor-facing behaviour).
- Scores (text matching, `services/evaluation.py: summarizer_scores`): ROUGE-L = F1 of the longest common subsequence between the patient's source-records text and the summary text (low by nature: the source is much longer than the summary); Clinical coverage = share of recorded medicines + lab/radiology test names + allergies named anywhere in the summary; Allergy recall = share of recorded allergies named in the summary's allergies field. Patients with nothing recorded are left out of that average. Run score = average over successfully scored patients.
- Tests: new `test_summarizer_scores_text_matching` in `backend/tests/test_admin_module.py`. NOT RUN here: no Python deps / node_modules in the sandbox (scoring functions were checked in isolation; JS syntax checked for i18n/hook/service only, JSX not compiled). Please run `pytest backend/tests` and `npm run build` on your machine.

## Relevant-history detection (doctor decision support) (30 Nov 2026)
- Assistant: new package `medical-assistant/backend/app/history/` (timeline.py, knowledge.py, retrieve.py, pipeline.py) and `POST /api/v1/history/relevant-events` (modes `llm` = whole timeline, `rag` = retrieved events, `rag_kg` = retrieved + knowledge-table matches + timing check). Every returned link must cite a real timeline event; invented ids are dropped; `rag_kg` still returns table matches if the model is unreachable. Tests: `medical-assistant/backend/tests/test_history.py` (6 pass, run standalone).
- Retrieval is BM25-style lexical ranking (no embedding model needed). `knowledge.py` is a STARTER table (anthracyclines, trastuzumab, chest radiation, bleomycin, amiodarone, cisplatin, methotrexate): a clinician must review it. `rag/knowledge_base.json` is hospital info only, not medical knowledge.
- Portal: `POST /doctor/patients/{id}/history-links` (same access rule as the summary) and `HistoryLinksCard.jsx` on the doctor summary screen (not printed), EN + UR text.
- Evaluation (portal): new table `evaluation_history_cases` (model `HistoryBenchmarkCase`, migration `v014_history_cases.py`, registered in `main.py`, idempotent). Endpoints under `/admin/evaluation`: `GET/POST /history-cases`, `DELETE /history-cases/{id}`, `GET /history-cases/timeline/{patient_id}`, `POST /history-run`. The run sends every annotated case through `llm`, `rag`, `rag_kg` with the chosen model and reports macro precision / recall / F1 (`history_case_scores`, `run_history_comparison`). The comparison runs synchronously and is not stored.
- Admin UI: `HistoryEvaluationCard.jsx` in the Benchmark tab (pick patient, type complaint, tick truly relevant events, add case, run comparison). EN + UR text.
- Assistant: extra `POST /api/v1/history/timeline` (event list with ids for annotation).
- NOT RUN here (no Python deps / node_modules in the sandbox): backend pytest, assistant pytest beyond `test_history.py` standalone, `npm run build`, and the new JSX files are uncompiled. Run `pytest` in `backend` and `medical-assistant/backend`, then `npm run build`.

## Full history summary panel on the doctor Medical history summary screen (1 Dec 2026)
- UI: `frontend/src/components/doctor/HistoryOverviewPanel.jsx`, placed inside `DoctorSummary.jsx` (screen only, not printed). Minimize (title bar only), maximize (full-screen overlay, Esc or click outside restores). EN + UR text under `doctor.overview`.
- Doctor types current diagnoses (name, active/resolved), saved per patient; picks a format; generates the summary. Formats chosen by me (user delegated): problem-based list (diagnosis, treatment, status; default), chronological timeline, short narrative, bullet points by section.
- Portal: table `portal_patient_diagnoses` (model `PortalPatientDiagnosis`, migration `v015_diagnoses.py`, idempotent, soft delete). Routes in `routes/doctor_diagnoses.py` (doctor role + `related()` rule): GET/POST `/doctor/patients/{id}/diagnoses`, PATCH/DELETE `/diagnoses/{did}`, POST `/doctor/patients/{id}/history-summary` (format in body; nothing stored).
- Assistant: `app/history/overview.py` + `POST /api/v1/history/summary` (records + doctor-recorded diagnoses; model told never to add diagnoses). Test: `tests/test_history_overview.py` (2 pass standalone).
- NOT RUN here (no deps / node_modules): backend pytest, `npm run build`; new JSX uncompiled; portal routes not exercised.
- FIX (1 Dec 2026): the history summary panel is now a side-by-side column next to the summary cards (sticky on large screens, stacked on small, hidden when printing; minimize = title bar, maximize = full-screen overlay, Esc restores) and the summary is generated automatically when the screen opens and whenever the format changes (default: problem-based list). Adding/removing/resolving a diagnosis marks the summary as out of date; "Regenerate" refreshes it. Layout wrapper `doctor-summary-split` in `DoctorSummary.jsx`.

## Medical history summary screen redesign (1 Dec 2026)
- Design source: `Medical_history_summary___redesign.html` (header with avatar + name + print, amber allergy banner, three accent cards, history summary beside past appointments, related-events search). Frontend only: no backend, API, route, migration or database change.
- Layout (`pages/doctor/DoctorSummary.jsx`): back link + language switch, patient header (initials avatar, name, age, gender, last visit, Print summary), amber ALLERGY banner (all states kept: loading, error, rows with severity/reaction, "no known", "not recorded", last-changed line, Edit allergies), row 1 = Current diagnoses | Previous diagnoses | Current medicines, row 2 = Full history summary | Past appointments, row 3 = Current complaint | Recent results (with the preparing / slow / timeout / retry / cancel states), Lab and radiology reports, "More from the record", Possibly related past events, Back / Write prescription buttons.
- The old right-hand side panel (`HistoryOverviewPanel.jsx`) is removed. Its logic moved unchanged to `components/doctor/useHistoryOverview.js` (diagnoses add/resolve/reactivate/remove, auto summary on open and on format change, "out of date" notice, Regenerate). Its UI is now `components/doctor/HistoryOverviewCards.jsx` (`DiagnosesCard`, `PreviousDiagnosesCard`, `HistorySummaryCard`). Summary card keeps minimize and maximize (Esc restores).
- `SummaryCard.jsx`: optional `accent`, `count`, `actions` props (old calls unchanged). `HistoryLinksCard.jsx`: classes only.
- Medicines now show one row per line with a count; past appointments show doctor, department, date and a status pill (the `doctor.summary.pastAppointment` text key is no longer used).
- Print: unchanged content (hospital header, patient, allergies, medicines, past appointments, complaint, results, reports); diagnoses, history summary, related events and all buttons stay screen-only. New `.doctor-summary-grid--single` makes the medicines and appointments rows full width in print.
- i18n: new keys `doctor.overview.previousDiagnoses / noActive / noPrevious` (en + ur). FIXED an older bug: the Urdu `doctor.overview` and `doctor.history` texts sat in `ur.js`, which is replaced by `doctorUr.js` in `i18n/index.js`, so Urdu showed raw keys. They now live in `doctorUr.js` (the old dead copy in `ur.js` is left in place).
- Verified here: `npm run build` OK, 51 frontend tests pass. Rendered in Chromium with a faked API (English desktop and tablet, Urdu RTL, print view); add / resolve / remove diagnosis, maximize / Esc / minimize, format change, Regenerate, related-events search and the allergy editor all worked.
- NOT verified here: against the real backend and real data (API faked), backend pytest (no backend change was made).
## Step 6 - full-width assistant UI
- Updated the patient assistant route to use the full area beside the existing portal sidebar; the embedded chat now has a hideable 288px history panel, responsive header, centered 880px conversation/composer, and empty-state suggestion chips. Added optional title/subtitle text to the existing session handoff.
- Changed: `frontend/src/components/patient/PatientLayout.jsx`, `frontend/src/pages/dashboards/PatientChat.jsx`, `medical-assistant/frontend/src/App.jsx`, `medical-assistant/frontend/src/components/EmbeddedChat.jsx`, `Composer.jsx`, `ConnectedPill.jsx`, `HistoryList.jsx`, `Icons.jsx`, `medical-assistant/frontend/src/lib/i18n.js`; updated `e2e/assistant_height_check.py` for full-height iframe checks.
- Verified: portal frontend tests 44/44 pass; both production builds pass; mocked iframe checks cover the requested sizes plus 320px, with zero horizontal overflow and no console errors. Captured conversation and empty-state screenshots in `docs/design/medical-assistant/qa/`. Height and new-chat flows pass; desktop history hide/show passes at 1280/1440 and the history drawer opens/closes below 1024.
- Not verified / failing: at a 1024px portal viewport the iframe is only 780px wide after the portal sidebar, so the supplied inner-frame 1024px breakpoint selects drawer mode. This contradicts the desktop ≥1024px requirement and cannot be resolved under the restriction against extra session fields/protocol changes. Live backend flows were not exercised. The rest-of-site responsive audit remains incomplete; see `docs/design/medical-assistant/RESPONSIVE_AUDIT.md`.
