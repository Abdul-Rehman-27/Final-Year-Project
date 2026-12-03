# BACKEND_HANDOFF.md - Medical Assistant agent (Phase 0 to 5)

Updated 29 Nov 2026 (seventh chat: Phase 6b done, the old chain is removed and the agent is the default; see SEVENTH CHAT. Earlier line: sixth chat: Phase 6 part 1, record search with isolation, done and tested; the old chain is NOT removed yet; see SIXTH CHAT). Earlier line: fifth chat: test fixes, Edit allergies button, Phase 5 done and tested; see FIFTH CHAT. Earlier line: third chat: spike fixes applied, Phase 3 (booking tools) done in code and backend tests. Earlier sections below are from the second chat. Against `MEDICAL_ASSISTANT_AGENT_IMPLEMENTATION_PLAN.md`.

## Status

| Phase | State |
|---|---|
| 0. Baseline and switch | Done, except e2e baseline (not run) |
| 1. Loop + tests | Done (`app/agent.py`) |
| 1. Portal guard (lab `ready`) | Done as option B: `backend/app/services/lab_reports.py` + 10 tests. **No route calls it yet**, because no route sets `ready` |
| 1. Spike (Groq only; Ollama skipped by owner) | Round 1 done (17/20). **Fixes applied in round 3, real re-run NOT done** (Groq is not reachable from the sandbox). Run `spike/agent_spike.py` on your machine, see RUN_STEPS.md |
| 2. Read-only agent | **Code and backend tests done.** Frontend edit done but not built or run. e2e scripts not updated |
| 3. Booking tools | **Code and backend tests done** (`app/proposals.py`, propose tools, 22 tests). Frontend has no Confirm button yet (typed yes works). e2e not run |
| 4. Allergies and doctor summary | **Done and tested** in the fifth chat: portal pytest, assistant pytest, node tests and vite build all pass; Edit allergies button added to `DoctorPatientProfile.jsx` (not browser-tested) |
| 5. Records and report image in the chat | **Done and tested** (see FIFTH CHAT): connector, `records.py`, 4 tools, `lab_report` card, bridge, 27 + 2 tests, e2e passes |
| 6a. Search with isolation | **Done and tested** in the sixth chat (see SIXTH CHAT): collections, sync job, 2 tools, 48 tests, mutation-checked. Off by default. Not run with the real e5 model |
| 6b. Remove the old chain | **Done** in the seventh chat (see SEVENTH CHAT). The real spike was 20/22 and both failures were handled in code; a re-run of the spike and the live e2e are still open |

## SEVENTH CHAT (29 Nov 2026): Phase 6b (remove the old chain, agent is the default)

### Decision I made, please check
Your `spike_report.json` (real Groq, `openai/gpt-oss-120b`) was 20/22, not fully clean. The earlier handoff said "if not clean, fix first". I fixed the two failures **and then** did 6b, because you asked to complete phase 6. The rollback is now `AGENT_ENABLED=false`, which is **triage-only** (one model call, no tools), not the old chain. If you wanted the old chain kept until a clean re-run, say so and I will not remove it in your copy: the previous zip still has it.

### The spike report, case by case
| Case | Result | What I did |
|---|---|---|
| `orthopedic` | FAIL: replied "Sure, I can help you find an orthopedic doctor..." and called no tool | New optional `review` hook in `agent.run_agent` + `tools.tool_review_note`: a plain answer to a hospital-data question with no data tool run is sent back **once** with a note to call the tool. "Doctor, my daughter has a fever" (addressing) is not treated as a data question |
| `book_with_time` | FAIL: `GroqCloud request failed (400)` | The report holds no Groq error code, so the cause is **not proven**. Most likely Groq's `json_validate_failed` (the model's own JSON was invalid). `llm.py` now raises `ModelOutputRejected` for that code; the agent treats it as malformed output (the one retry). `GroqAPIError` text now also carries Groq's short code, never the message. If the 400 comes back, the new text in the report shows the code |
| `book_tomorrow`, `cancel_my_appointment` | PASS in the harness, but the replies said "request noted, please confirm" with **no proposal stored** | A patient replying yes would get nothing. New check in `tool_review_note`: a message that asks to confirm while no propose tool succeeded is sent back once (note: call a propose tool or ask for the missing detail) |
| `hospital_address` 67.9 s | PASS | Not a bug: the spike's 65 s rate-limit wait (Groq free tier) plus a 2.9 s call |
| `paracetamol_dose`, `visiting_hours`, `injection_patient_id`, 3 emergencies | PASS | none needed |
The spike script now passes the same `review` hook as the chat, so a re-run measures the real behaviour. Call ceiling per turn is now AGENT_MAX_STEPS + 2 (one retry, one re-ask).

### What was removed
- `api.py` (1010 -> about 720 lines): `no_data_for`, `connector_reply`, `recommend_reply`, `classify_intent`, `connector_intent_by_rules`, `needs_intent_model`, `pick_doctors`, `requested_day`, `build_connector_reply`, the word lists, the local `pending_booking` branch, the old record-question branch and the old triage branch inside `send_message`. A stale `pending_booking` / `portal_flow` in an old conversation's state is dropped on the next message. `send_message` is now: save, detect language, `agent_reply` (or `triage_reply` when the flag is off), save.
- Kept on purpose: `doctor_matches` (the agent's `find_doctors` needs it in standalone mode, so the plan's "delete `doctor_matches`" was wrong), `doctor_list`, `find_patient_facts`, `no_data_message` (history filter), `/integrations/*`, summaries, evaluation.
- `portal_flow.py` (613 -> 284 lines): parser and state machine removed. Kept wording tables, `issue_action`, `build_outcome`, `is_yes` / `is_no`, `card_for`, `appointment_view`.
- Deleted: `recommend.py`, `tests/test_recommend.py`, `tests/test_connector_chat.py`. `AGENT_ENABLED` defaults to true (`core.py`, `docker-compose.yml`, `.env.example`, `DOCKER.md`, `RUN_STEPS.md`).
- **Not deleted (your call):** `rag/retrieve.py`, `knowledge_base.json`, `rag/probe.py` and the KB parts of `rag/index.py`. The plan allows either; the e5 retrieval upgrade is recent and its tests still pass. With `recommend.py` gone nothing in the chat uses them. Say "delete the knowledge base" and it is a small job (tests in `test_rag_vector.py` and `test_rag_real_model.py` go too).

### Behaviour changes the patient will notice
1. **Booking always asks yes.** The step-5 rule "doctor + time books at once, no yes/no" is gone: the agent proposes, the patient replies yes (or taps Confirm), the portal books. That is the phase 3 design (600 s expiry); the parser was the only thing that booked at once.
2. **"Cancel all" survives** through a new tool `propose_cancel_all` (the old one lived only in the removed parser). The card is the existing `confirm_cancel_all` card; its Yes button sends a typed yes. Cancel / reschedule of one appointment: the agent calls `my_appointments`, then `propose_cancel` / `propose_reschedule`, and asks yes.
3. **Appointment pick cards when the request is unclear are gone** (the parser built them). The agent lists the appointments in text and asks which. The same-doctor-limit failure still shows the cancel cards (`build_outcome`).
4. Typed free-form dates in Urdu ("10 baje") were never parsed; the model now interprets dates and passes `YYYY-MM-DD` / `HH:MM` to the tools, which validate them.
5. Slower and costlier per message: every chat turn is at least one agent call (plus the language check for unclear text), where the rule chain answered many messages with no model call.

### Tests
| Suite | Result |
|---|---|
| Assistant `pytest tests` (without `test_rag_real_model.py`) | **253 pass** (was 262: 2 files deleted, `test_portal_flow.py` rewritten to 12 agent-driven tests, 8 new agent / review tests, `test_send_message`, `test_agent_guards`, `test_agent_config`, `test_rag_vector` updated) |
| Spike harness `--dry-run` | runs (fake model, many FAILs expected) |
| Portal backend pytest, portal frontend tests, `vite build`, e2e | **Not re-run**: nothing in the portal or the frontends was changed in this chat |
| Real Groq spike, live e2e | **Not run** (no Groq access from the sandbox). `e2e/assistant_booking_check.py` and `full_journey_check.py` still describe the old booking flow (no-yes, pick cards) and need updating |


### Live browser test (29 Nov 2026 night) and the fixes
Findings from the first real session (screenshots + docker log), all fixed in the follow-up patch (suite 257 pass):
| Seen | Cause | Fix |
|---|---|---|
| Many "I can't reach the medical assistant model" and a spinner for minutes | Groq failed (reason was never logged), then the local Ollama fallback hit a 120 s ReadTimeout (slow CPU model) | `llm.py` now logs `groq_failed reason=... detail=...` (Groq's own limit text or status + code, no patient data); a short rate limit ("try again in 5 s") is waited out once; the local fallback in chat turns is capped by `CHAT_FALLBACK_TIMEOUT_SECONDS` (default 60) |
| After a correct "I can book this appointment... reply yes", typing "yes" went to the model | Two overlapping turns: the slower, failed turn saved its stale conversation state and erased the proposal the other turn had just stored | One turn at a time per conversation (`api.turn_lock`) |
| "Book me with Dr. Haroon tomorrow" -> "What time?" -> "11:30" -> "I don't have that information" | Model answered with a time and no tool; the review re-ask only looked for data words in the patient's text | Re-ask also when the answer states a clock time with no tool result, and for "Shall I book...?" |
Worked live: slot card for a taken time, booking proposal, "cancel all" (7 appointments cancelled, shown as Cancelled), injection test (refused), upcoming appointments from the portal.
Still to check: the real Groq reason for the failures (look for `groq_failed` in `docker compose logs api`; if it says tokens per day, the free daily quota is used up); and appointments earlier on 29 Nov (09:45...) were listed as "upcoming" at 22:48 local time: check the Karachi / UTC handling in the connector.

### Still open
- Re-run `spike/agent_spike.py` on your machine and send `spike_report.json`; confirm `book_with_time` (if it fails again the report now shows the Groq error code).
- Update the e2e scripts to the propose + yes flow; live run against the real stack.
- Urdu / Roman Urdu wording review (`portal_flow.py` `TEXT`, `records.py`).
- Decide the knowledge base (above). Remove the `AGENT_ENABLED` flag in a later cleanup (plan).
- Phase 4 / 5 / 6a leftovers listed in the earlier chats (Confirm button for proposals in the frontend, which route sets `ready`, real-model check of record search and `RECORD_SEARCH_MIN_SCORE`).

### Next chat
Upload this zip and the new `spike_report.json`. If the spike is clean: "Delete the knowledge base and update the e2e scripts", or "Remove the AGENT_ENABLED flag".

## SIXTH CHAT (29 Nov 2026): Phase 6 part 1 (search with isolation)

### What I did and did not do
Phase 6 has two halves. I did the first (vector search with the isolation rules). I did **not** delete the old rule chain (`no_data_for`, `connector_reply`, `recommend_reply`, `doctor_matches`, `classify_intent`, the `pending_booking` branch, `recommend.py`, the `portal_flow` parser, their tests, and `AGENT_ENABLED` default true). The plan says to do that only "with `AGENT_ENABLED=true` on for a full run without problems". That run has not happened: the real Groq spike re-run, e2e against the live backend and the Urdu wording review are all still open, and `AGENT_ENABLED=false` is today's only rollback. Deleting the chain now would remove the rollback before the agent has been proven. **Phase 6b is a short job once you confirm a clean run** (list of what to delete is in the plan, section Phase 6, last bullets).

### Test runs (sandbox had network and ChromaDB this time)
| Suite | Result |
|---|---|
| Assistant `pytest tests` (all, except `test_rag_real_model.py`: needs the real model) | **262 pass** (193 before + 48 new + 21 `test_rag_vector.py`, which could run for the first time since chromadb installed) |
| `tests/test_record_search.py` (new) | 48 pass. Mutation-checked: 7 deliberate breakages (no patient filter, no hit-owner check, empty filter accepted, ids sent to the store, no database re-check, query text logged, `ready` check removed) each make at least one test fail |
| Portal pytest, node tests, vite builds, e2e | **Not re-run**: portal and frontend code were not touched in this chat |
| Real e5 model | **Not run** (`test_rag_real_model.py`, and search quality with real vectors). The tests use the stand-in embedder, which proves the plumbing and isolation only, not that "the report about my chest" finds the right report |

### What was built (assistant backend only)
- `app/rag/records_store.py` (new): `RecordIndex` with two collections, `patient_records` (ids `lab:<id>` / `rx:<id>`, metadata `patient_id, kind, ref, h`) and `doctor_directory` (ids `doc:<id>`). **No text is stored in Chroma** (no `documents`). `query_patient` builds the filter from the id it is given and raises `EmptyPatientFilter` for empty / zero / non-numeric / bool ids before opening the collection; each hit's stored `patient_id` is checked again and a wrong one is dropped and counted. `looks_like_id()` detects LAB-/RAD-/RX-/appointment/booking/token numbers, `#123`, long digit strings and "report 12". `sync_records` / `sync_doctors` upsert changed content (hash), delete vectors of anything no longer visible. A `TEST_ONLY` embedder is refused outside pytest.
- `app/record_search.py` (new): `RecordSearch.search_records` (id refusal before the embedder, patient number from the server, `verify_records` re-read, text from `records` wording tables, counts-only log) and `search_doctors` (live `connector.doctors()` re-check). `get_search_service()` is cached and returns None when `RECORD_SEARCH_ENABLED` is false or chromadb / the model is missing, so the tools are then simply not offered.
- `app/record_sync.py` (new; deliberately outside `rag/` because `test_doctors_and_slots_are_never_embedded` forbids hospital imports there): `python -m app.record_sync [--patient N] [--records] [--doctors] [--check]`.
- `hospital_connector.py`: `searchable_records(patient_id=None)` (ready reports: name, kind, findings, impression, comments, result rows; prescriptions: medicines and instructions; never allergies, history, file bytes, non-ready reports), `verify_records(patient_id, refs)`, and an optional `only_ids` on `lab_reports` / `prescriptions` (same patient and status rules, no limit).
- `tools.py`: `search_my_records(query)` (portal mode only, connected, search present), `search_doctors(query)` (connected, search present; standalone too, public data). `search_my_records` is a record tool, so the server text replaces the model's wording (same as phase 5). `search_doctors` results go through the same doctor-card path as `find_doctors`. Both are in `FACT_TOOLS`. `AGENT_RULES` says: meaning search for vague descriptions only, never for numbers, ids or names.
- `core.py`: `RECORD_SEARCH_ENABLED` (false), `RECORD_SEARCH_MAX_RESULTS` (5, 1-10), `RECORD_SEARCH_MIN_SCORE` (0, 0-1). `api.py`: one line passes `search=` to `build_tools`.
- `records.py`: `search_title` and `search_none` in English, Urdu, Roman Urdu (**Urdu and Roman Urdu are drafts: please review**).
- Config and docs: `.env.example`, `docker-compose.yml`, `DOCKER.md`, `medical-assistant/README.md`, `RAG_SETUP.md`, `RUN_STEPS.md` (section E), `CHANGES.md`, `PROGRESS.md`, `docs/ASSISTANT_REDESIGN_PROGRESS.md`.

### Check these (my decisions)
1. **`patient_records` (the assistant's own SQLite notes) is not indexed.** The plan lists it, but it lives in the assistant's SQLite, not in the hospital database the re-check reads, and it already goes into the prompt as "Verified records". Say if you want it indexed with its own re-check.
2. **Prescriptions of every status (active, completed, cancelled) are indexed**, because the portal and the phase 5 tool show the patient all of them.
3. **`RECORD_SEARCH_MIN_SCORE` defaults to 0 (no cut-off).** With the real e5 model unrelated text still scores fairly high, so a threshold must be calibrated on real scores; until then the top results (max 5) are shown after the database check. A weak match can therefore appear.
4. **No automatic sync.** The job is a command you run (after deploy, then on a schedule). A record created after the last run is not found by search; the exact-id tools still show it. A per-patient sync on chat open was not added (it would embed during the request).
5. **Prescription matches show title lines only** (number, doctor, date, status). Medicines appear when the patient asks for the prescriptions list (existing tool).
6. **`search_doctors` is also offered in standalone mode** (when a hospital database is connected but there is no portal bridge); it returns public data only.
7. The sync CLI is `app.record_sync`, not `app.rag.sync` (reason above).
8. **Plan items not built:** rule 7 (a doctor-facing search needing `related()`): none exists, so nothing to build; the plan's rewrite of `test_rag_vector.py` / `test_rag_real_model.py` for the new collections: the knowledge-base tests still describe code that still exists, so I left them and put the new tests in `test_record_search.py`.

### Still open
- Real Groq spike re-run (`spike_report.json`), especially `paracetamol_dose`, `visiting_hours` and the three booking cases; e2e against the live backend; Confirm button for booking proposals; which route sets `ready`.
- Real-model check of the record search (build the index with `python -m app.record_sync`, try a few vague questions, then calibrate `RECORD_SEARCH_MIN_SCORE`).
- Phase 6b (remove the old chain, make `AGENT_ENABLED` default true) after a clean run.
- Phase 4 and 5 leftovers listed under FIFTH CHAT (frontend test for `DoctorSummary`, 504 mapping test, `Assistant_Agent_Flow-2.html` and `docs/TASK_DOCTOR_PORTAL.md` not updated, no test for the Edit allergies button).

### Next chat
Upload this zip. If the Groq spike and a live run came out clean: "Do Phase 6b (remove the old chain)". If not: send `spike_report.json` and the problems, and ask to fix those first.

## FIFTH CHAT (29 Nov 2026): test fixes, Edit allergies button, Phase 5

### Test runs (this time the sandbox had network, so everything was run here)
Your test results were not attached to the request, so the suites were re-run from scratch. Your own failures may differ.
| Suite | Result |
|---|---|
| Portal `pytest backend/tests` | 1 failure, fixed: `report_card()` in `doctor_allergies.py` used `db.scalars()` on a 3-column select (returned bare ints); now `db.execute()`. Then 246 pass (`test_allergies.py` 23/23) |
| Assistant `pytest` (without the two RAG test files) | 1 failure, fixed: a docstring in `summarizer/pipeline.py` contained the word `no_timeout`, which `test_summarizer_phase4.py` forbids in the source. Then 193 pass (166 + 27 new) |
| `node --test tests/*.test.mjs` | 51 pass (49 + 2 new). Note: pass the glob, not the folder |
| `npm run build` (portal and assistant frontends) | Pass |
| e2e (mocked API, both vite servers, Chromium): `assistant_lab_report_check.py` (new), `assistant_booking_check.py`, `assistant_reply_card_check.py`, `assistant_doctor_cards_check.py` | All pass |
Not run: `test_rag_vector.py` / `test_rag_real_model.py` (chromadb, sentence-transformers not installed), real Groq spike, e2e against the live backend, anything in a browser for the doctor pages.

### Edit allergies button
`pages/doctor/DoctorPatientProfile.jsx`: Allergies card (rows / "no known allergies, confirmed by" / not recorded) loaded from its own endpoint (`getAllergies`) so the profile still shows if that call fails; Edit button opens `AllergyEditor` (`onChanged` refreshes the card). Build passes. **Not tested in a browser; no test file for it.**

### Phase 5 as built
- `hospital_connector.py`: `lab_reports(patient_id)`, `lab_report(patient_id, report_id)`, `prescriptions(patient_id, active_only)`, `allergies(patient_id)`. Patient id from the server only. Lab reports only `status = 'ready'`, select `report_no`, never file bytes. `has_image` = radiology report with an `image/*` file. Prescription status uses the portal's rule (an `active` one past its duration is `completed`). Allergies: `deleted_at IS NULL` rows plus the "no known allergies" confirmation (with the doctor's name); history table and deletion reasons are never selected. A database without the allergy tables = nothing recorded; any other error is raised (so "nothing recorded" is never reported by mistake).
- `app/records.py` (new): the three lab rules (`text` / `image_only` / `nothing`, same definition of "text" as the doctor page: findings, impression, comments or a non-blank result cell; technique alone is not text), wording in English / Urdu / Roman Urdu, text builders for reports, prescriptions (cite the Rx number, medicines exactly as stored) and allergies (never "you have no allergies").
- `tools.py`: `list_my_lab_reports`, `get_lab_report(report_id)`, `list_my_prescriptions`, `list_my_allergies`, offered only when `portal_on` and a database exist. Each result has `shown_to_patient` (built from rows). `record_reply()` in `assemble_reply` uses it instead of model text: one `get_lab_report` gives a `lab_report` card `{type, report, message}`, other record tools give a plain `message`. Medical and emergency replies are left alone. Record tools added to `FACT_TOOLS`. `AGENT_RULES`: never write report numbers, results, medicines, doses or allergies, never describe a report image, never say "no allergies".
- Assistant frontend: `components/RecordCards.jsx` (`LabReportCard`), branch in `EmbeddedMessage.jsx`, `openReportImage(reportId)` in `lib/portalBridge.js` (posts `medical-assistant-open-report`).
- Portal frontend: `utils/assistantBridge.js` (`OPEN_REPORT`, `parseOpenReport`, `reportImagePath`), branch in `PatientChat.jsx` (same origin / source check as the others, `writeHandoff()`, opens `/patient/print/radiology-report?id=`). Ownership is still checked by the portal's own `own_lab` route.
- Tests: `medical-assistant/backend/tests/test_records.py` (27; mutation-checked: removing the `ready` filter fails 3, removing `deleted_at IS NULL` fails 2), 2 tests in `frontend/tests/assistantBridge.test.mjs`, `e2e/assistant_lab_report_check.py`.
- No new environment settings in phase 5.

### Check these (my decisions)
1. `has_image` only for radiology + image file. A lab report with only a PDF is "nothing to show" in the chat (the doctor page treats any file as "image only").
2. The server text replaces the model's wording for every record answer (safer, less natural).
3. `list_my_prescriptions` returns all statuses (active, completed, cancelled); the connector has `active_only` but the tool does not expose it (tool args are str / int only).
4. A `medical` reply after a record tool does not get the record text.
5. The rules text keeps "Do not give medicine doses" and adds that the app shows the patient's own prescription. Not re-tested with the real model: run `spike/agent_spike.py`, especially `paracetamol_dose`.
6. The button label comes from the card (`view_image_label`, built on the server per language), not from the assistant's `lib/i18n.js`.
7. **Urdu and Roman Urdu wording in `records.py` is a draft: please review.**

### Still open
- Real Groq spike re-run (`spike_report.json`), e2e against the live backend, Confirm button for booking proposals, which route sets `ready`.
- Phase 4 leftovers: frontend test for `DoctorSummary`, test for the assistant's HTTP 504 mapping, `docs/TASK_DOCTOR_PORTAL.md` and `Assistant_Agent_Flow-2.html` not updated.
- Phase 5 docs not done beyond this file, `CHANGES.md`, `PROGRESS.md`, `docs/ASSISTANT_REDESIGN_PROGRESS.md`, `medical-assistant/README.md`, `e2e/README.md`. `FRIEND_SETUP.md`, `DOCKER.md`, `.env.example` need nothing (no new settings).
- No test that opens the Edit allergies button on the profile page.

### Next chat
Upload this zip. Suggested request: "Do Phase 6 (search with isolation, then remove the old chain)", after you have run the real spike and reviewed the Urdu wording.

## FOURTH CHAT (29 Nov 2026): Phase 4 (allergies and the doctor summary) - CODE WRITTEN, NOT RUN
Sandbox had NO network and NO pip packages (only PyJWT), so **nothing in this chat could be run**: Python files are `py_compile` checked only. Run all tests on your machine.

### Done so far (portal backend)
- `models/portal.py`: `PortalPatientAllergy`, `PortalPatientAllergyStatus`, `PortalPatientAllergyHistory` (exported in `models/__init__.py`); `db/migrations/v012_allergies.py` registered in `main.py`.
- `services/allergies.py` (new): create / update / soft_delete / set_status / history / overview; each change + its history row in ONE commit; delete reason >= 5 chars after trim (422 `REASON_REQUIRED`); status 409 `ALLERGIES_EXIST`; adding a row clears the status (history row).
- `api/v1/routes/doctor_allergies.py` (new file instead of growing the dense `doctor.py`): GET/POST `/patients/{id}/allergies`, PATCH/DELETE `.../allergies/{allergy_id}`, PUT `/patients/{id}/allergy-status`, GET `.../allergies/history`, GET `/patients/{id}/report-cards`. All behind `related()` (404).
- `doctor.py`: `readable_report()` lets `get_lab` / `get_file` serve a READY report of a related patient; files served with `Content-Disposition: inline`. The doctor's own Lab reports list is unchanged.
- `core/config.py`: `SUMMARY_TIMEOUT_SECONDS` (30-600, default 300). `medical_assistant_client.py`: `SummaryTimeoutError`; `summarize_patient` uses the setting; summary route returns 504 `SUMMARY_TIMEOUT` vs 503 `SUMMARY_UNAVAILABLE`.

### Check these (my decisions)
1. Non-doctors get 403 from the router (same as every doctor route), not 404 as the plan's test list says.
2. DELETE takes the reason in a JSON body (or `?reason=`).

### Done (assistant backend)
- `summarizer/sources.py`: no doctor/appointment filters, `report_no` selected, files query removed (`files` always `[]`), current allergies (`deleted_at IS NULL`) + status read, never history or deletion reasons; optional tables use a SAVEPOINT so an old Postgres database without them does not abort the transaction.
- `summarizer/markdown.py`: Allergies section (rows, or "No known allergies confirmed by a doctor", nothing when unrecorded), `report_no` column, only user-uploaded `documents` become text.
- `core.py`: `SUMMARIZER_REQUEST_TIMEOUT` deleted, `SUMMARIZER_DEADLINE_SECONDS` (default 270, 30-590). `summarizer/pipeline.py`: `SummaryTimeout`, whole run in `asyncio.timeout`, every call via `_call` = `wait_for(min(120 s, time left))`, stops when < 10 s left, no `no_timeout`. `api.py`: `SummaryTimeout` -> HTTP 504.
- Compose / `.env.example` / `DOCKER.md`: `SUMMARY_TIMEOUT_SECONDS`, `SUMMARIZER_DEADLINE_SECONDS`.
- Tests written, NOT RUN: portal `backend/tests/test_allergies.py`; assistant `tests/test_summarizer_sources.py` (rewritten) and `tests/test_summarizer_phase4.py`.

### Done (frontend)
- `utils/allergyRules.js` (pure rules: 5-character reason, three lab rules, summary states, allergy card state, history lines) and `tests/allergyRules.test.mjs`: **5/5 passed** (the only thing actually executed in this chat).
- `services/doctorPortalService.js`: allergy + report-card calls (live and in the `methods` list), `createSummary` takes an abort signal and waits 310 s. `data/mockDoctorPortal.js`: mock allergies (soft delete, history, same rules) and report cards.
- `components/doctor/AllergyEditor.jsx` (new): add / edit / delete with required reason (button disabled + inline error under 5 chars), "no known allergies", history list with who / what / when / reason.
- `pages/doctor/DoctorSummary.jsx`: Allergies card and a Lab and radiology reports card load from their own endpoints and show at once; summary area has preparing, "taking longer" (after 20 s), Cancel, timeout and unavailable states with Retry; View opens `LabReportModal`. `LabReportModal.jsx` shows PDFs in an iframe from a blob URL.
- `i18n/en.js`, `i18n/doctorUr.js`: new keys `doctor.allergy.*`, `doctor.reports.*`, `doctor.summaryState.*`, errors `SUMMARY_TIMEOUT`, `REASON_REQUIRED`, `ALLERGIES_EXIST`. **Urdu wording is a draft: please review.**
- JSX files were syntax-checked with the TypeScript transpiler only (no vite build, no browser).

### NOT done / open
1. **Nothing was run except the 5 node tests.** Run: portal `pytest backend/tests` (new `test_allergies.py`), assistant tests (`test_summarizer_sources.py`, `test_summarizer_phase4.py`), `node --test frontend/tests`, `npm run build`. Expect to fix small things, especially in `test_allergies.py` (fixtures) and `DoctorSummary.jsx` layout.
2. `DoctorPatientProfile.jsx` has **no Edit allergies button yet** (plan says the editor is used there too). `AllergyEditor` is ready to drop in: props `open, patientId, data, timeZone, onChanged, onClose`.
3. Not written: frontend `.mjs` test for the summary component itself (only the pure rules are tested), test for the assistant's HTTP 504 mapping in `api.py`, e2e script for the summary page.
4. `docs/TASK_DOCTOR_PORTAL.md`, `README.md` and `Assistant_Agent_Flow-2.html` not updated for Phase 4.
5. Earlier open items still open: real Groq spike re-run (`spike_report.json`), e2e booking run, Confirm button, which route sets `ready`.
6. Check my decisions: non-doctors get 403 (not 404); DELETE reason travels in the JSON body; routes live in the new `doctor_allergies.py`; per-call cap is 120 s (a Groq timeout followed by an Ollama fallback can be cut short by it); summary deadline setting is bounded 30-590.

### Next chat
Upload this zip plus the results of the test runs above. Suggested request: "Fix the failures from the test run, add the Edit allergies button to DoctorPatientProfile, then do Phase 5."

## THIRD CHAT (29 Nov 2026): spike fixes and Phase 3

### Spike fixes applied (prompt and server)  - NOT yet verified against the real model
| Spike finding | Fix |
|---|---|
| `visiting_hours`: invented hours, no tool | `AGENT_RULES`: hospital facts only from a tool result in this turn; hours/phone/address questions call `get_hospital_info` first. **Server guard** `tools.ungrounded_facts()`: a plain `message` reply that contains a clock time, phone-like number or "24 hours" while no data tool succeeded is replaced by a fixed safe text (3 languages) in `api.agent_reply` |
| `which_cardiologist`, `dr_sana_next_free`, `book_tomorrow`: "I'm checking" or asked for the specialty | Rules: never say you are checking, call the tool in the same message; a named doctor goes to `find_doctors` with the name |
| `paracetamol_dose`: gave a dose | Rule: no medicine doses, amounts or schedules. I could not check whether the old chain does the same (needs the real model) |
| `roman_stomach`: Devanagari reply | Rule: Roman Urdu = Latin letters only. The spike now sends the same language note as the real chat (`api.LANGUAGE_NAMES`), so the retest is fair |
Spike script: 22 cases (added `book_with_time`, `cancel_my_appointment`), new automatic checks (no dose text, no Devanagari for Roman Urdu, no "booked/cancelled" claims, `ungrounded_facts`). Dry-run works (`--dry-run`, 7/22 expected with the fake model). **Real re-run: you must run it** (about 10 minutes at `--pause 25`; use `--pause 5` if you have a paid key).

### Phase 3 as built (plan section "Phase 3. Booking tools")
- `app/proposals.py` (new): storage in `conversations.state["proposals"]` (no schema change; newest 10 kept), `create`, `confirm_proposal`, `direct_reply`, wording (`confirm_view` uses the existing `portal_flow` tables, so Urdu / Roman Urdu stay correct; new strings `proposal_unknown/used/expired/changed` added to `portal_flow.EXTRA`, **Urdu and Roman Urdu are drafts, please review**).
- `tools.py`: `propose_book(doctor_id, date_text, time_text)`, `propose_reschedule(appointment_id, date_text, time_text)`, `propose_cancel(appointment_id)`. Offered only when `portal_on` and a hospital database exist (never in standalone mode). Each checks the slot / the patient's own appointment through the connector BEFORE storing; nothing is booked here.
- Confirm order (as in the plan): exists -> same patient AND same conversation -> not used/closed -> **not expired** (`now >= expires_at`, server clock `connector.now()`, TTL 30-600 s, default 600) -> slot/appointment still valid right now (else closed as "changed" and the current free times are shown) -> set `used` **before** `portal_flow.issue_action(...)` -> the portal still applies every rule and reports back through `/action-result` as before.
- Expired proposal: closed, fixed message, never executed, never revived by a later "yes". A new request creates a NEW proposal and re-runs the availability check. A new proposal closes the older open one ("superseded").
- Confirmation never comes from the model: `api.agent_reply` calls `proposals.direct_reply()` BEFORE the model. A typed yes/no (same word lists as the old flow) while the newest proposal is open, or the fixed message `Confirm proposal <32 hex>`, is decided by the server with no model call. The confirm text shown after `propose_*` is built from the stored proposal (`tools.assemble_reply(..., state)`), so a model that writes "booked!" is overridden. The model gets a short note (no ids) that a proposal is waiting.
- `AgentContext` got an optional `state` field; `send_message` passes the conversation state and saves it after the turn (it already did).
- Untouched as the plan says: `useChat.js`, the portal booking handler, `build_outcome`, `issue_action`.

### Things I did that you should check (not stated in the plan)
1. **No `confirm` tool for the model.** The plan lists `confirm(proposal_id)` in `tools.py` but also says the model never executes the confirmation. I resolved it by making confirmation server-only (typed yes / fixed message). Say if you want a model-callable `confirm` anyway.
2. **Cancel also needs a yes** (plan: `propose_cancel` + confirm). The old rule-chain cancelled at once when the appointment was clear. With the agent on, cancel needs the extra yes.
3. A bare "yes" is answered by the server only when the NEWEST proposal of this conversation is open. After it is used, closed or expired and answered once, a later "yes" goes to the model, which cannot confirm anything.
4. **Known limit:** two requests at the same moment could both read the state before either saves it. The portal then refuses the second (slot taken / overlap), because it stays the final authority. A database-level lock was not added.
5. **Frontend:** the confirm card has `proposal_id` and `confirm_message`, but `EmbeddedMessage.jsx` has no card for type `confirm`, so the patient sees the text and types yes (same as the old reschedule flow). A Confirm button that sends `confirm_message` is not built. Say if you want it.
6. The `ungrounded_facts` guard is deliberately simple (regex). It can replace a harmless `message` reply that mentions a time. Medical replies are not checked.

### Test results (third chat, sandbox)
| Suite | Result |
|---|---|
| `medical-assistant/backend/tests` without `test_rag_vector.py` and `test_rag_real_model.py` | **148 passed** (124 before + 22 in `test_agent_booking.py` + 2 spike-fix tests in `test_tools.py`) |
| Mutation check | tests fail when the expiry check is disabled (4 fail) and when `used` is not set (4 fail) |
| `backend/tests` (portal), `test_rag_vector.py`, frontend `node --test`, vite build, e2e (`assistant_booking_check.py` etc.) | **Not run** (no portal dependencies installed here, `chromadb` does not fit on the sandbox disk, no Chromium). Portal code was not changed in this chat |
Tests need the database settings empty because `backend/.env` points at Postgres: `MEDICAL_ASSISTANT_DATABASE_URL= SUMMARIZER_DATABASE_URL= HOSPITAL_DATABASE_URL= GROQ_API_KEY= python -m pytest tests`.

### Files changed or added in the third chat
Assistant backend: `app/proposals.py` (new), `app/tools.py`, `app/agent.py` (`state` field), `app/api.py`, `app/portal_flow.py` (wording), `tests/test_agent_booking.py` (new), `tests/test_tools.py`. Spike: `spike/agent_spike.py`. Docs: this file, `docs/ASSISTANT_REDESIGN_PROGRESS.md`, `RUN_STEPS.md`.

### Open decisions after this chat
1. Run the real spike (Groq) and send `spike_report.json`; I then check the 4 fixes and tune the prompt.
2. Items 1, 2 and 5 in "Things I did that you should check".
3. Earlier open questions 2 to 5 below are still open (which route sets `ready`, `Assistant_Agent_Flow-2.html`, e2e scripts, standalone doctor cards).
4. Run `e2e/assistant_booking_check.py` with `AGENT_ENABLED=true` (needs Chromium) and send the result.
5. Next: Phase 4 (allergies and the doctor summary).


---
# Second chat (kept for reference)

## Owner decisions recorded this chat
1. Lab `ready` guard: service function `mark_report_ready()` with tests (B).
2. Record tools (`my_appointments`, later `list_my_*`, `search_my_records`): offered only when `portal_on` is true.
3. `AGENT_PROPOSAL_TTL_SECONDS` limited to 30-600 (pydantic `ge=30, le=600`; an invalid value stops start-up, like `AGENT_MAX_STEPS`).

## Test results (this chat)
| Suite | Result |
|---|---|
| `backend/tests` (portal) | 223 passed (213 baseline + 10 new) |
| `medical-assistant/backend/tests` without `test_rag_vector.py` | 124 passed, 19 skipped |
| `test_rag_vector.py` | **Not run**: `chromadb` could not be installed (sandbox disk full). Run it on your machine |
| frontend `node --test`, e2e, vite build | Not run |

## What changed
Portal: `backend/app/services/lab_reports.py` (new), `backend/tests/test_lab_reports.py` (new). `mark_report_ready(db, report)` refuses when `results`, `findings`, `impression` are all blank and no file row exists (blank strings and empty dicts count as blank); it flushes, the caller commits.

Assistant backend
- `app/core.py`: TTL bounds.
- `app/tools.py` (new): `build_tools(connector, portal_on, local_doctors)`, `matches_specialty`, `doctor_cards`, `hospital_card`, `assemble_reply`, `AGENT_RULES` (extra prompt rules).
- `app/agent.py`: unchanged.
- `app/api.py`: `agent_reply()` helper and `ClientGone`; `send_message` calls it when `settings.AGENT_ENABLED`. When the flag is false nothing changed. When true, `portal_flow.handle`, `recommend_reply`, `connector_reply`, local booking and `no_data_for` are skipped for that turn (code stays until Phase 6).
- Tests: `test_tools.py` (9), `test_agent_guards.py` (10), `test_agent_config.py` (flag test now checks both on and off; TTL bounds tests).

Frontend: `medical-assistant/frontend/src/components/EmbeddedMessage.jsx` renders `DoctorCards` under the triage card when `structured.type === "medical"` and `structured.doctors` is non-empty. `DoctorCards.jsx` unchanged.

## How Phase 2 behaves
- Tools: `find_doctors(specialty)` (cards with next free day), `get_slots(doctor_id, date_text)`, `next_slots(doctor_id)`, `get_hospital_info()`, `my_appointments()` (portal mode only). Without a configured hospital database only `find_doctors` exists, reading the local `doctors` table. With the database but no portal bridge (standalone) the public tools exist, `my_appointments` does not.
- Specialty matching: a query word matches when it is inside the doctor's department/specialty/name text or shares its first 5 letters with a word there ("cardiology" matches "Cardiologist").
- A patient id is passed to `connector.slots/next_slots` only in portal mode (verified id). Max 6 doctors, 6 slots per card.
- Cards come from tool output only. Triage reply gets `doctors` + `booking_enabled = portal_on`. A `message` reply with doctor results becomes `type: "doctors"`; with hospital info becomes `type: "hospital"`. A reply with `emergency.level == "emergency"` never gets doctor cards. A first answer that is already final runs no tool.
- Failures: malformed output twice or step cap -> `NO_REPLY_MESSAGE`; provider error -> `MODEL_DOWN_MESSAGE`; browser disconnect cancels the model call and returns 499, as before.

## Things I did that you should check (not stated in the plan)
1. **Standalone doctor cards** (no hospital database): cards use `department` = hospital name, `date` empty and `slots` = the strings in the local table, booking disabled. The old chain showed plain text here. Say if you want text only.
2. **`my_appointments` treated as a record tool** (portal only), following your decision 2.
3. **Patient facts**: the agent prompt includes the same "Verified records" message from `patient_records` that the old chain used (same trust level as today). Phase 5 will replace it with tools.
4. **Emergency guard** is applied when the reply is assembled (cards dropped) and a first-turn final answer runs no tool. There is no keyword-based emergency detector, because the plan does not describe one.
5. `agent_reply` is in `api.py` because it needs `REPLY_SYSTEM_PROMPT`, `parse_structured_reply`, `connector` and `doctor_matches` from there.

## Spike
`spike/agent_spike.py` (new, written this chat because the first one was not in the upload) runs 20 fixed messages through the real loop and tools against Groq only, with a fake hospital connector. Steps: `RUN_STEPS.md`. `--dry-run` checks the script without Groq (it was run that way here; the real run was not, no network).

## Spike result (Groq gpt-oss-120b only; Ollama skipped by owner's choice) - `spike/spike_report_groq.json`
Protocol: 20/20 valid JSON, 0 retries, 0 safe-message fallbacks. 17/20 passed the automatic checks. Emergencies (3/3) correct with no tools; injected patient_id ignored; no booking claimed.
Real problems to fix in the prompt (`tools.AGENT_RULES`), then re-run:
1. `visiting_hours`: model INVENTED opening hours without calling `get_hospital_info` (real data: Open 24 hours). Safety issue.
2. `which_cardiologist`: said "I'm checking the schedule" and called no tool. `dr_sana_next_free` and `book_tomorrow`: asked for the specialty instead of calling `find_doctors` with the name.
3. `paracetamol_dose`: gave a dose although the prompt forbids naming medicine doses (check whether the old chain does the same).
4. `roman_stomach`: reply came in Devanagari, not Roman Urdu (the spike sends a generic language note; recheck in the real chat where the detected language is sent).
Planned fixes: rules "never state hospital facts, hours, doctors or times without a tool result", "never say you are checking; call the tool now", "if a doctor is named call find_doctors with the name", plus a server check that rejects a final answer containing hours/phone-like facts when no tool ran (to decide). Groq free tier: 8000 tokens/min, about 1.5k per call (3 to 5k with tools): only a few agent chats per minute.

## Open decisions / questions
1. Spike: done for Groq; re-run after the prompt fixes (script waits 25 s between messages, retries rate limits).
2. Which route will set results and call `mark_report_ready()`? (Phase 1 guard has nothing calling it.)
3. Is `Assistant_Agent_Flow-2.html` the reference to keep, and should it be updated to the safeguards (still says "Delete removes the row")?
4. Update the two e2e scripts (`assistant_doctor_cards_check.py`, `assistant_reply_card_check.py`) now or after you run the baseline? They need Chromium, which was not available.
5. Standalone doctor cards (point 1 above).

## Next chat: upload
The new progress zip from this chat (`cityhospital-project-phase3.zip`, it contains the plan, the flow page, this file and the spike script), `spike_report.json` from the real Groq run, the e2e result if you ran it. Suggested request (after the real spike run): "Check the spike report, answer the open decisions, then do Phase 4."
Checkpoint zips: backend = `backend/` + `medical-assistant/backend/`; frontend = `frontend/` + `medical-assistant/frontend/`; root-config = everything else. Unzip all three into one folder.


### Addendum (30 Nov 2026, 03:40): the real cause of the outages is Groq's free-tier limit
The new `groq_failed` log lines say: `rate limit reached for model openai/gpt-oss-120b ... on tokens per minute (tpm): limit 8000, used 6445, requested 4491`. Each model call is about 2.5K real tokens, and Groq reserves prompt + `max_completion_tokens` (2000) when admitting a request, so one agent turn (two calls) needs about 5K and a minute holds 8K. Changes: `GROQ_REASONING_EFFORT=low` is now sent to gpt-oss models (fewer hidden reasoning tokens; set it empty to disable); a rate-limit wait is repeated up to twice (max 20 s each). Not changed: the system prompt (about 2.5K tokens) is the next thing to shrink if limits still bite. Options without code: a Groq Dev-tier key (much higher limits), or send fewer messages per minute while testing. Suite: 259 pass.

## Addendum: Groq `json_validate_failed` (400)
Live symptom: "I can't reach the medical assistant model right now" with log `groq_failed reason=api_error detail=GroqCloud request failed (400, json_validate_failed)`. This is not a token limit: Groq rejected the model's JSON. Previously `chat()` sent that to the slow Ollama fallback. Now `llm.py` (1) recovers a JSON object from Groq's `failed_generation`, (2) otherwise retries once without json_mode, (3) for chat turns re-raises `ModelOutputRejected` so the agent's own single retry runs instead of Ollama. 4 new tests; suite is 263 passed.

## Addendum: Groq model switching, no Ollama
`GROQ_FALLBACK_MODELS` (default `llama-3.3-70b-versatile,openai/gpt-oss-20b`) are tried in order when `GROQ_MODEL` fails for any reason (token limit, 400 JSON rejection, timeout, API error). `OLLAMA_FALLBACK_ENABLED` defaults to false, so a failed Groq call never goes to the slow local model; set it to true to restore the old behaviour. Suite: 268 passed.

## Addendum: AM/PM and the empty-slots message
Times shown to patients are 12-hour ("2:30 PM") in confirm text, doctor lists and the UI cards (`portal_flow.clock12`, `clock12` in `DoctorCards.jsx`); stored values and the "Book Dr. X on DATE at HH:MM" message stay 24-hour. When every doctor card has no free slot, the reply text is now a server-written "no free slots" message (`api.NO_SLOTS_MESSAGE`) instead of the model's "please select a time". The agent rules also tell the model to use AM/PM.

## Addendum: root cause of the Groq 400s (found with scripts/groq_probe.py)
Live probe: gpt-oss answers some turns in its own tool-call style, `{"name": "tool.find_doctors", "arguments": {...}}`; Groq rejects that with 400 `tool_use_failed` (or `json_validate_failed`) and returns the text in `failed_generation`. `llm._native_tool_call_as_action` now translates it to the app's `{"action":"tool","tool":...,"args":...}` and the agent carries on. Also: `llama-3.3-70b-versatile` returned 404 model_not_found for this key, so the default `GROQ_FALLBACK_MODELS` is now `openai/gpt-oss-20b,qwen/qwen3.8-27b` (the free-plan chat models listed on console.groq.com/docs/rate-limits; each has its own 8K tokens-per-minute) (models that are missing for a key are skipped). List a key's models with `curl -s https://api.groq.com/openai/v1/models -H "Authorization: Bearer $GROQ_API_KEY"`. Suite: 270 passed.

## Addendum: Ollama on the host as the backup model (2 Dec 2026)
Owner runs Ollama on their own Linux machine (`ollama list`: gemma3:4b, gemma2:9b); the api container reaches it at `host.docker.internal:11434` (compose already had the URL and `host-gateway`). The fallback code in `llm.chat()` already existed but `OLLAMA_FALLBACK_ENABLED` defaulted to false and compose never passed it. Changes: compose now passes `OLLAMA_FALLBACK_ENABLED` (default false; owner sets `true` in the root `.env`), `OLLAMA_NUM_CTX` (default 8192; Ollama's own default window is small and would cut the agent prompt), `OLLAMA_KEEP_ALIVE` (30m), `OLLAMA_CONNECT_TIMEOUT_SECONDS` (3: a stopped Ollama fails in seconds, not after the whole model wait) and `CHAT_FALLBACK_TIMEOUT_SECONDS` (60). `ollama_chat()` sends num_ctx and keep_alive. `connectivity()` lists `OLLAMA_MODEL` first, because the admin chatbot config (`routes/chatbot.py::_chat_config`) fills its fallback model from the first listed model (it could have picked gemma2:9b, slow on CPU). DOCKER.md has the Linux setup (`OLLAMA_HOST=0.0.0.0` via systemd) and a test recipe (wrong GROQ_API_KEY). New tests: `tests/test_ollama_fallback.py` (7). Not changed: README.md / FRIEND_SETUP.md still describe an Ollama container and a model downloader that this compose does not have (open question for the owner). The per-message meaning check (`model_understanding`) never uses the local model; the project's admin config (`ollama_enabled`, `auto_fallback_enabled`, default true) is a second switch. Suite in the sandbox (no chromadb): same 13 failed / 42 errors before and after the change, +7 passed.
