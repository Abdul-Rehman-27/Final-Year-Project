# Medical Assistant agent: implementation plan for the existing project

Source of truth for the design: `Assistant_Agent_Flow.html`.
Target code: the `medical-assistant/` folder (FastAPI + React, own service) plus the CityHospital portal (`backend/`, `frontend/`) that embeds it.
Written against the code in `repo-for-claude.zip` as uploaded on 29 Nov 2026. Line numbers are from that zip and will drift.

**Governing rule: patient safety and data privacy come before convenience.** Where a choice trades convenience against either, the safer option wins. The safeguards below (proposal expiry, search isolation, allergy audit trail) are requirements, not options.

---

## 1. What exists today (verified in the code)

| Area | File | What it does today |
|---|---|---|
| Chat entry | `medical-assistant/backend/app/api.py`, `send_message` (about lines 705-838) | One long rule chain: detect language, `portal_flow.handle`, `recommend_reply`, `connector_reply`, local test booking via `state["pending_booking"]`, `no_data_for` word rules + `find_patient_facts`, then the triage prompt `REPLY_SYSTEM_PROMPT` |
| Rule-chain helpers in `api.py` | `no_data_for`, `doctor_matches`, `connector_reply`, `recommend_reply`, `classify_intent`, `connector_intent_by_rules`, `pick_doctors`, word lists | Replaced by the agent |
| Keep in `api.py` | `REPLY_SYSTEM_PROMPT`, `parse_structured_reply`, `structured_to_text`, `safe_fallback_text`, language helpers (`detect_language`, `language_of`), `get_history`, session routes, `action_result`, `/summaries/*`, `/evaluation/respond` | Unchanged |
| Booking bridge | `portal_flow.py` (601 lines): parser and state machine (about 350 lines) plus `issue_action`, `build_outcome`, wording tables (`words`, `detail_lines`, `doctor_card`) | Keep `issue_action`, `build_outcome`, wording tables. Remove the parser and `step`/`handle` |
| Hospital data | `hospital_connector.py` `HospitalConnector`: `hospital()`, `doctors()`, `slots()`, `next_slots()`, `appointments()` | Reused as is. Add lab, prescription and allergy queries |
| Model layer | `llm.py` `chat(messages, max_tokens, json_mode, provider, ...)` with Groq then Ollama fallback | No tool support. Stays unchanged: the JSON loop uses `json_mode` |
| Retrieval | `rag/` (embedder, `vector_store`, `retrieve`, `index`, `probe`, `knowledge_base.json`) | Indexes only the knowledge base. Used only by `recommend.py`. No patient or doctor index exists |
| Summarizer | `summarizer/sources.py`, `markdown.py`, `pipeline.py`, and `api.py` `_summary_response`, `/summaries/by-patient` | Scoped to the requesting doctor, reads lab PDFs, no allergy data |
| Portal doctor routes | `backend/app/api/v1/routes/doctor.py`: `summary` (POST `/patients/{id}/summary`), `get_lab`, `get_file`, `related()` | Summary calls `summarize_patient(..., timeout=120)` in `services/medical_assistant_client.py`. Lab routes limited to `requested_by_doctor_id == user.id` |
| Portal models/migrations | `models/portal.py` (`PortalLabReport`, `PortalLabReportFile`, `PortalClinicalSummary`), `db/migrations/v001..v011` (all use `Base.metadata.create_all`) | Next migration is `v012` |
| Assistant UI | `medical-assistant/frontend/src/components/EmbeddedMessage.jsx` (picks a card by `structured.type`), `DoctorCards.jsx`, `StructuredReply.jsx`, `hooks/useChat.js`, `lib/portalBridge.js` | Needs doctor cards under a triage card, a `lab_report` card, `openReportImage` |
| Portal embed | `frontend/src/pages/dashboards/PatientChat.jsx`, `frontend/src/utils/assistantBridge.js` | Handles `medical-assistant-portal-action` and `medical-assistant-open-token`. Needs one more branch |
| Doctor UI | `frontend/src/pages/doctor/DoctorSummary.jsx`, `DoctorPatientProfile.jsx`, `components/doctor/LabReportModal.jsx`, `services/doctorPortalService.js`, `data/mockDoctorPortal.js`, `i18n/en.js`, `i18n/doctorUr.js` | Allergies card, reports card, editor, preview popup |

Two things in the code that the design page did not know about:

1. **`rag/` is only consumed by `recommend.py`** (`departments()`, `retrieve()`), and `test_rag_vector.py`, `test_rag_real_model.py` test it. Deleting `recommend.py` and `knowledge_base.json` (as the page says) leaves `rag/retrieve.py` dead. Decision for phase 6, below.
2. **`SUMMARIZER_REQUEST_TIMEOUT: int = 120` exists in `medical-assistant/backend/app/core.py` but is not used anywhere.** The real 120 s is hard-coded in the portal's `summarize_patient`. The model layer also has its own per-call timeouts (Groq 90 s, Ollama 120 s) and the chunked summary path calls the model several times in a row. So the portal's wait must be raised on the portal side. A search of the whole repo (all file types) found the setting only in its definition, so it is safe to delete once a used replacement exists (phase 4).

Standalone mode also matters: when the portal bridge or the hospital database is not configured (`portal_on` is false), the chat uses the local SQLite `doctors` table (`doctor_matches`, `/integrations/doctors`). The agent must keep working there with read-only tools.

---

## 2. Target design in one paragraph

`send_message` keeps saving the message, detecting language and saving the reply. Between those it calls `run_agent(...)`: a JSON loop (max 4 steps) where the model returns either `{"action":"tool","tool":...,"args":{...}}` or `{"action":"final","reply":{...}}`. The `reply` is the same triage JSON `REPLY_SYSTEM_PROMPT` already produces. Tools wrap `HospitalConnector`, proposals in `conversations.state`, and (later) vector search. The server supplies the patient ID, drops tools on an emergency, and builds every card from tool output, never from model text. Booking, moving and cancelling still end in the existing `issue_action` -> portal page -> `/action-result` -> `build_outcome` path.

---

## 3. Phases

Each phase ends with a checkpoint zip and an update to `BACKEND_HANDOFF.md`. Each phase is shippable with `AGENT_ENABLED=false` (the old chain stays until phase 6).

### Phase 0. Baseline and switch (small)

- Run the existing backend tests (`backend/tests`, `medical-assistant/backend/tests`), frontend tests (`frontend/tests/*.mjs`) and the e2e scripts in `e2e/` and record which pass. This is the comparison point.
- `medical-assistant/backend/app/core.py`: add `AGENT_ENABLED: bool = False`, `AGENT_MAX_STEPS: int = 4`, `AGENT_PROPOSAL_TTL_SECONDS: int = 600` (confirmed).
- Read `backend/app/api/v1/routes/chatbot.py` and the frontend `useChat.js` to confirm where `payload.patient_id` comes from (JWT-derived by the portal, or sent by the frame). The agent uses the same `payload.patient_id` the chain uses today, so trust does not get worse, but write down what it is.

Done when: baseline recorded, flag exists and does nothing.

### Phase 1. Spike and small independent guard

- New `medical-assistant/backend/app/agent.py` with only the loop, schema validation, one retry on malformed output, 4-step cap, and a log line for each parse failure (no patient text in the logs). Test it with a scripted fake `chat` function first.
- Spike script (not shipped): run 20 real messages against `gpt-oss-120b` and `gemma3:4b` (both through `llm.chat`, so the Groq-to-Ollama fallback is exercised). Record tool choice errors.
- Independent portal guard: in the portal lab backend (the route/service that marks a report `ready`), refuse `ready` when `results`, `findings` and `impression` are all empty and the report has no image file. Add a backend test.

Done when: the loop passes scripted tests and the spike shows both models can follow the JSON protocol.

### Phase 2. Read-only agent

New files
- `medical-assistant/backend/app/tools.py`: wrappers. Every wrapper takes `patient_id` from the server and ignores any ID the model supplies.
  - `find_doctors(specialty)`: portal mode -> `connector.doctors()` filtered by department/specialty (the connector already returns both). Standalone mode -> the local `doctors` table. Vector search comes in phase 6.
  - `get_slots(doctor_id, date)`, `next_slots(doctor_id)` -> `connector.slots`, `connector.next_slots`.
  - `get_hospital_info()` -> `connector.hospital()`. `my_appointments()` -> `connector.appointments(patient)`.
- `agent.py` gets the prompt: the tool list and rules, with the existing `REPLY_SYSTEM_PROMPT` kept intact as the shape of `final.reply`.

Edits
- `api.py` `send_message`: after `detect_language`, `if settings.AGENT_ENABLED: answer, structured, result = await run_agent(...)` else the old chain. Keep the saving code before and the insert/update/return code after.
- Server guards in `agent.py`: if the first output is an `emergency` triage reply, run no tools. Cards (`doctors`, `hospital`) are built from tool results, not model text. The model only picks which tool ran.
- Reply assembler: triage reply stays `type: "medical"`; attach `structured["doctors"]` and `structured["booking_enabled"] = portal_on` when `find_doctors`/`get_slots` ran. Standalone `type: "doctors"` replies keep working.
- Frontend `EmbeddedMessage.jsx`: render `DoctorCards` under the triage card when `structured.type === "medical"` and `structured.doctors` exists. `DoctorCards.jsx` is unchanged.

Tests
- New `tests/test_agent.py` (scripted fake model), `tests/test_tools.py`, `tests/test_agent_guards.py` (emergency drops tools, patient ID injection ignored, step cap, malformed JSON retry).
- Update `e2e/assistant_doctor_cards_check.py` and `e2e/assistant_reply_card_check.py`.

Done when: with `AGENT_ENABLED=true`, symptom messages give triage plus doctor cards, hospital and appointment questions answer from live data, emergencies show no doctor cards.

### Phase 3. Booking tools

- `tools.py`: `propose_book`, `propose_reschedule`, `propose_cancel`, `confirm(proposal_id)`. Proposals are saved in `conversations.state` (no schema change) with id, patient, conversation, params, expiry and a `used` flag.
- `propose_*` checks the slot is free (`connector.slots`) before it stores anything, and stores `expires_at = now + AGENT_PROPOSAL_TTL_SECONDS` (600).
- `confirm` checks, in this order: the proposal exists, belongs to this patient and this conversation, is not `used`, and is **not expired**. An expired proposal is rejected with a fixed message and is never executed, never silently extended and never revived by a later "yes". The patient must ask again, which creates a **new** proposal and so runs a **fresh availability check**. The expired proposal is marked closed.
- For a proposal that is still valid, `confirm` re-checks that the slot (or, for a move or cancel, the appointment) is still free and still the patient's right before it acts. If it changed, the proposal is closed and the patient gets the current options. The portal's own booking rules stay the final authority.
- It sets `used` before it calls `portal_flow.issue_action(...)`, so a repeated "yes" cannot book twice. Use the server clock (`connector.now()`), never a time from the model or the browser.
- Keep `portal_flow.issue_action`, `build_outcome`, `words`, `detail_lines`, `doctor_card`. Build the confirm text from the existing wording tables so Urdu and Roman Urdu stay correct.
- Both a typed "yes" and a fixed confirm message must work (decided). The model never executes the confirmation; the server verifies the stored proposal.
- Standalone mode (`portal_on` false): do not offer the `propose_*` tools at all.
- Doctor-card taps already send `"Book {name} on {date} at {slot}"` (`bookMessage`); the agent resolves that reliably.
- `useChat.js`, the portal booking handler and `build_outcome` are not touched.

Tests: `test_agent_booking.py` (propose then confirm, repeat confirm refused, wrong patient refused, wrong conversation refused, expired refused at 601 s and accepted at 599 s with a fixed clock, expired then "yes" never books, slot taken between propose and confirm is refused, new proposal after expiry re-runs the availability check). Re-run `e2e/assistant_booking_check.py`.

Done when: book, move and cancel work end to end through the portal with the flag on.

### Phase 4. Allergies and the doctor summary (portal and assistant)

Portal backend (`backend/`)
- `models/portal.py`:
  - `PortalPatientAllergy`: `id`, `patient_id` (FK users, indexed), `substance`, `reaction`, `severity`, `note`, `created_by_doctor_id`, `created_at`, `updated_by_doctor_id`, `updated_at`, and soft-delete fields `deleted_at`, `deleted_by_doctor_id`, `deletion_reason`. A row is never physically removed.
  - `PortalPatientAllergyStatus`: `patient_id` PK, `no_known_allergies`, `confirmed_by_doctor_id`, `confirmed_at`.
  - `PortalPatientAllergyHistory` (append-only audit trail): `id`, `patient_id`, `allergy_id` (nullable for status changes), `action` (`created`, `updated`, `deleted`, `status_set`, `status_cleared`), `changed_by_doctor_id`, `changed_by_name` (the doctor's name at that moment, so the trail stays readable if a name changes later), `changed_at` (server time), `reason`, `before` (JSON), `after` (JSON). No route and no code path updates or deletes history rows.
- `db/migrations/v012_allergies.py` using `Base.metadata.create_all`, like `v009`, creating all three tables.
- `routes/doctor.py`:
  - Authorization on every allergy route: signed-in doctor (existing `get_current_user` for the doctor router) **and** `related(db, user.id, patient_id)`; otherwise 404. Any related doctor may edit any allergy row regardless of who created it, and every change records who made it.
  - `GET /patients/{id}/allergies` (current, not deleted), `POST /patients/{id}/allergies`, `PATCH /patients/{id}/allergies/{allergy_id}`, `DELETE /patients/{id}/allergies/{allergy_id}` with a **required** `reason` (at least 5 characters after trimming whitespace, otherwise 422; the check is on the server, not only in the form), `PUT /patients/{id}/allergy-status`, and `GET /patients/{id}/allergies/history` (full trail including deleted records; any doctor related to the patient may read it, nobody else).
  - **History must show clearly who did what.** Each history entry returned has: the action (created, edited, deleted, no-known-allergies set or cleared), who did it (name and doctor ID), the timestamp, the deletion reason for deletes, and for edits which fields changed from what to what. Entries are ordered newest first and are never merged or hidden. A deleted allergy still appears in the history with its full details at deletion time, marked as deleted.
  - Delete is a soft delete: set `deleted_at`, `deleted_by_doctor_id`, `deletion_reason`, write a history row with the full `before` state. Edits write a history row with `before` and `after`. The status route writes `status_set`/`status_cleared` rows. The row change and its history row are written in one database transaction, so there is never a change without a trail (and no history row without a change).
  - The status route returns 409 while current allergy rows exist; adding a row clears the status (with a history row).
  - Every read path that feeds the summary, the agent or the Allergies card filters `deleted_at IS NULL`. Deleted records appear only in the history view.
  - Logs carry IDs and actions only, never allergy text.
  - **Allergies and report cards load separately from the AI summary** (plan change, for patient safety): `GET /patients/{id}/allergies` returns current rows with the status record and "last changed by / at"; a new `GET /patients/{id}/report-cards` returns one card per ready report of the patient (`id`, `report_no`, `test_name`, `kind`, text fields, files with `kind` and id). Both are fast database reads behind `related()`. The `summary` route keeps returning only `fields`. This way the doctor sees allergies and reports immediately, and they stay visible if the AI summary is slow, times out or fails.
  - `get_lab`, `get_file`: also allow a `ready` report when `related(db, user.id, r.patient_id)`. Serve PDFs inline (media type `application/pdf`, no `attachment` disposition) so the popup can preview them. The doctor's own Lab reports list stays limited to their requests.
  - `appointment_id` stays validated (the doctor's own appointment for this patient) and only identifies the page. It does not filter the history.
- `core/config.py`: `SUMMARY_TIMEOUT_SECONDS: int = 300`, validated to a sane range (30 to 600) so a bad value cannot disable the limit. `services/medical_assistant_client.py`: `summarize_patient` uses it instead of the literal `120`. A timeout (`httpx.TimeoutException`, or a 504 from the assistant) maps to a distinct portal error `SUMMARY_TIMEOUT` (504); any other failure stays `SUMMARY_UNAVAILABLE` (503). The page shows a different message for each (see the frontend notes).

Assistant backend (`medical-assistant/backend/app/`)
- `summarizer/sources.py` `CityHospitalSource.records`: remove `scoped`, `prescription_scoped`, `report_scoped`; select `report_no` in the reports query; read current allergies (`deleted_at IS NULL`) and the status record, and never the history table or deletion reasons (wrap in `try/except` like `patient_records`, since old databases may not have the tables); delete the `files` query so no `portal_lab_report_files.data` bytes are read. `doctor_id` and `appointment_id` stay in the signature but no longer filter.
- `summarizer/markdown.py` `records_to_markdown`: add an Allergies section (rows, or "No known allergies confirmed by a doctor"), add `report_no` to the reports columns, remove the `records["files"]` loop. Keep `_file_text` because `POST /summaries` (user upload) still uses it.
- `api.py` `summarize_by_patient`: no change except that `records["files"]` is now always empty.
- `core.py`: **delete `SUMMARIZER_REQUEST_TIMEOUT`** (verified unused everywhere) and replace it with a setting that is actually used: `SUMMARIZER_DEADLINE_SECONDS` (default 270, always below the portal's 300). `summarizer/pipeline.py` `summarize_records` wraps the whole chunk-and-merge work in `asyncio.timeout(settings.SUMMARIZER_DEADLINE_SECONDS)`, so the assistant stops spending model calls once the portal has given up, and a timeout raises the existing error path (503, no PHI in the log). A deadline hit returns 504 (`SUMMARY_TIMEOUT`) from `/summaries/by-patient`, not 503, so the portal can tell a timeout from a failure.
  - **Per-call timeouts.** Every model call in the summary path (each chunk, the merge, the JSON repair call) goes through `llm.chat` with its normal bounded timeouts (Groq 90 s, Ollama 120 s); `no_timeout=True` is never used there. In `pipeline.py` each call is additionally wrapped in `asyncio.wait_for` with `min(per-call limit, time left until the deadline)`, so no single call can run past the overall 270 s. If less than a minimum useful time remains (for example 10 s), the summary stops with the timeout error instead of starting another call.
  - Timeout layers after the change: per model call (90 s or 120 s, capped by the time left), whole summary on the assistant (270 s), portal wait (300 s).
  - The summary chunk loop stays sequential, so the worst case is predictable; a test with a fake slow model proves the deadline.

Portal frontend (`frontend/`)
- `pages/doctor/DoctorSummary.jsx`: Allergies card renders the rows, or "No known allergies" with who confirmed it, or the existing "Not recorded / ask the patient". Add a Lab and radiology reports card applying the three lab rules (text; image-only fixed line; nothing yet) with a View button per file. Add an Edit allergies button. Allergies and report cards load from their own endpoints and appear straight away. The summary area has a proper loading state: a "preparing the summary" message at once, a "this is taking longer than usual because the record is large" message after about 20 seconds, and a Cancel button that aborts the request. On `SUMMARY_TIMEOUT` it shows a timeout message that says the summary took too long, that allergies and reports above are still correct and available, and a Retry button. On `SUMMARY_UNAVAILABLE` it shows the existing "could not create a summary" message with Retry.
- New `components/doctor/AllergyEditor.jsx` (add, edit, delete with a required reason of at least 5 characters (button disabled and an inline error until it is met), "No known allergies", and a history view listing each entry as "Created by Dr X on date", "Edited by Dr Y on date: reaction mild to severe", "Deleted by Dr Z on date. Reason: ...", including deleted records, with times shown in the portal's Karachi time like the rest of the doctor pages), used on the summary card and on `DoctorPatientProfile.jsx`. The Allergies card shows who last changed an entry and when.
- `components/doctor/LabReportModal.jsx`: reuse for the popup (same page, no download link); extend it to show PDFs in an embedded viewer from a blob URL.
- `services/doctorPortalService.js` (and its `methods` list), `data/mockDoctorPortal.js`, `i18n/en.js`, `i18n/doctorUr.js`: allergy calls, mock data, labels, the fixed image-only line, the loading, "taking longer" and timeout messages, and the history wording in both languages.

Tests
- Portal: allergy routes (`related()` 404 for strangers and for non-doctors, 409 rule), edit by a different related doctor allowed and recorded with that doctor's ID, delete without a reason, or with a reason under 5 characters after trimming (for example four letters plus spaces), refused (422), delete is soft (row kept, excluded from every read, present in history), every create/update/delete/status change writes exactly one history row in the same transaction, history is append-only and unreachable for unrelated doctors and patients, any related doctor can read the full history, each history entry carries actor name and ID, timestamp, reason for deletes and before/after for edits, the doctor-name snapshot survives a later name change, the allergy and report-card endpoints work while the summary route is made to time out, summary response shape, relaxed lab routes both ways (ready report of a related patient allowed; not ready or unrelated patient 404).
- Assistant: update `test_summarizer_sources.py` (no filters, report number, allergies, no files); markdown test for the allergy section and for no file text; pipeline test with a fake slow model: the whole summary stops at `SUMMARIZER_DEADLINE_SECONDS`, no call outlives the time left, no `no_timeout=True`, deadline returns 504.
- Frontend: a `.mjs` test for the report-card rules, the loading / "taking longer" / timeout / unavailable states of the summary area, and the 5-character reason rule; extend `tests/*` as needed.

Done when: a related doctor can add, edit and soft-delete allergies with a full audit trail, the summary shows whole history including other doctors' records, files open in a popup, nothing file-related reaches the model, allergies and reports show even when the AI summary times out, and the doctor sees a loading state and a clear timeout message.

### Phase 5. Records and report image in the chat

- `hospital_connector.py`: add `lab_reports(patient_id)`, `lab_report(patient_id, report_id)`, `prescriptions(patient_id, active_only)`, `allergies(patient_id)` (with `deleted_at IS NULL`). All filter on the patient ID; lab reports only `status = 'ready'`. The current summarizer SQL selects no report number, so select `report_no` here. `has_image` is true only for radiology reports with an image file. Never select file bytes.
- `tools.py`: `list_my_lab_reports`, `get_lab_report(id)` (returns the stored text plus `{report_id, has_image}` and the three rules), `list_my_prescriptions`, `list_my_allergies` (current, non-deleted rows only; says "none recorded" or "no known allergies, recorded by Dr X", never "no allergies"; never shows history or deletion reasons to the patient). The lab rules are enforced in the tool: text -> show it with the report number; empty text with image -> fixed apology line per language, then the button, model never describes the image; neither -> nothing to show yet.
- Cards: `lab_report` card built from the tool result. Prescription answers cite the prescription number.
- `EmbeddedMessage.jsx`: add the `lab_report` card with the View report image button.
- `lib/portalBridge.js`: add `openReportImage(reportId)`, a copy of `openTokenPage` that posts `medical-assistant-open-report`.
- Portal `PatientChat.jsx`: one new branch beside the token one: check origin, accept only a whole-number id above 0, call `writeHandoff()`, open `/patient/print/radiology-report?id=`. `RadiologyReportPage`, `ReportImage.jsx`, `useReportImages.js` and the patient lab routes (`own_lab` ownership check) need no change.
- Tests: connector tests (`test_hospital_connector.py`), tool tests for the three lab rules, `frontend/tests/assistantBridge.test.mjs` for the new message type; new `e2e/assistant_lab_report_check.py`.

### Phase 6. Search with isolation, then remove the old chain

**What vector search is for.** Reuse `rag/embedder.py` and `rag/vector_store.open_client`; do not build parallel infrastructure. Vector search is only for fuzzy, meaning-based lookups: "the report about my chest", symptom to department, "something I was prescribed for sugar". **Anything with an exact ID or name uses conventional SQL**: report numbers (`LAB-`/`RAD-`), prescription numbers, appointment and booking numbers, doctor IDs, and a doctor's name. Those go through `connector` queries (`get_lab_report(id)`, `list_my_prescriptions`, `connector.doctors()` name match). The tool prompts and the tool code both enforce this: an ID-shaped argument never goes to the vector store.

**Isolation rules (all required before any result reaches the model):**
1. **Server-side filter, never model-supplied.** `search_my_records` builds the patient filter from the server's `payload.patient_id`. A call with an empty or missing patient filter is refused in code, and a patient ID in the tool arguments is ignored.
2. **Re-verify every hit against the database.** The vector store returns only IDs and scores. For each hit the wrapper re-reads the row from Postgres by ID, checks `patient_id` equals the caller and that the record is still patient-visible (report `ready`, prescription issued, allergy not deleted, not hidden), and builds the text for the model from that row. A hit that fails any check is dropped. The model never receives text straight from the vector store.
3. **Index only what the patient may see in the portal.** Ready lab and radiology report text, issued prescriptions, `patient_records`. Not indexed: non-ready reports, deleted or audited allergy data (allergies are read live from SQL by `list_my_allergies`, never through vectors), doctor-private notes, the audit history, file bytes.
4. **Separate collections** for patient records and the doctor directory, so a query on one can never return the other.
5. **Doctor directory** index holds only public data: name, department, specialty of active doctors with a schedule. Booking still goes through `connector.slots` and the portal.
6. **Sync keeps privacy true.** The Postgres-to-vector job removes vectors when a record is deleted, hidden or changes visibility, and the re-verification in rule 2 covers any delay.
7. **Doctor-side authorization.** This agent is patient-facing. If any doctor-facing semantic search is added later, it must call `related(db, doctor_id, patient_id)` before it queries and apply the same re-verification. The doctor summary does not use vector search.
8. **Logging.** Log tool name, result counts and dropped-hit counts, never query text or record text.

Other steps:
- Decide the fate of the rest of `rag/`: `retrieve.py`, `knowledge_base.json`, `probe.py` and the KB parts of `index.py` can be deleted once `find_doctors` no longer needs `departments()`. Rewrite `test_rag_vector.py` and `test_rag_real_model.py` for the new collections. If you would rather keep the KB, keep `retrieve.py` and delete only `recommend.py`.
- New Postgres-to-vector sync job for patient records and the doctor directory.
- Tests (required, not optional): patient A cannot retrieve patient B's records with a crafted query or crafted tool arguments; an empty patient filter is refused; a hit whose row now belongs to another patient, is not ready, or is deleted is dropped; ID-shaped queries never reach the vector store; collections are not mixed; logs contain no query text.
- With `AGENT_ENABLED=true` on for a full run without problems: delete from `api.py` `no_data_for`, `connector_reply`, `recommend_reply`, `doctor_matches`, `classify_intent`, the local `pending_booking` branch and unused word lists. Delete `recommend.py`. In `portal_flow.py` remove the parser/state machine (about 350 of 601 lines). Remove `test_portal_flow.py` parser tests, `test_recommend.py`, `test_connector_chat.py`, and the matching parts of `test_send_message.py`; rewrite them as agent tests with the scripted fake model.
- Make `AGENT_ENABLED` default true, then remove the flag in a later cleanup.

---

## 4. Config, docs, handoff

- Assistant env: `AGENT_ENABLED`, `AGENT_MAX_STEPS`, `AGENT_PROPOSAL_TTL_SECONDS`. Assistant env also: `SUMMARIZER_DEADLINE_SECONDS`. Portal env: `SUMMARY_TIMEOUT_SECONDS`. Add to `.env.example`, `docker-compose.yml`, `DOCKER.md`, `FRIEND_SETUP.md`.
- Docs to update: `medical-assistant/README.md` (sections "Chat and appointment behavior", "Hospital connector (step 3)", "Book / change / cancel in the chat (step 4)", "Retrieval", "Clinical summaries"), `CHANGES.md`, `PROGRESS.md`, `docs/ASSISTANT_REDESIGN_PROGRESS.md`, `BACKEND_HANDOFF.md`.
- Keep `Assistant_Agent_Flow.html` in `docs/` as the design reference. **The page must be updated to match these safeguards before it is filed** (see section 6): its allergy section still says "Delete removes the row", has no audit trail or deletion reason, and does not mention the expiry re-check or the search isolation rules.

## 5. Risks and how each is handled

| Risk | Handling |
|---|---|
| Small local model (`gemma3:4b`) fails the JSON protocol | Phase 1 spike. One retry, then a plain safe fallback reply. Malformed output never triggers an action |
| Wrong patient data via the model | Wrappers ignore any patient ID in tool args and use the server's `payload.patient_id` |
| Double booking by repeated "yes" | `used` flag set before `issue_action` |
| Whole-history summary exposes other doctors' records | Accepted. Access still requires `related()`. Documented on the design page |
| Longer summaries exceed time limits | Three layers: per model call (Groq 90 s, Ollama 120 s), whole summary on the assistant (`SUMMARIZER_DEADLINE_SECONDS`, 270 s), portal wait (`SUMMARY_TIMEOUT_SECONDS`, 300 s). Hash cache avoids repeat calls |
| Stale or replayed booking confirmation | 600 s expiry on the server clock, expired proposals rejected and closed, new proposal re-checks availability, slot re-checked at confirm |
| AI summary slow or timed out hides safety information | Allergies and report cards load from separate fast endpoints; the summary area shows loading, "taking longer" and timeout states with Cancel and Retry |
| Allergy record altered or erased without trace | Soft delete with required reason, append-only history written in the same transaction, every change attributed to a doctor |
| Deleted allergy still shown | Every read path filters `deleted_at IS NULL`; tests cover summary, agent and card |
| Semantic search leaks another patient's data | Server-built patient filter, empty filter refused, every hit re-read and re-checked in Postgres, text for the model comes from the database, separate collections |
| Fuzzy match on an exact ID or name picks the wrong record | IDs and names use SQL lookups only; vector search is never used for them |
| Connector copies portal slot rules | Already documented in `hospital_connector.py`; tools do not add new copies |
| Old databases lack the new tables | `v012` migration; assistant reads wrapped in `try/except` |
| Rollback | `AGENT_ENABLED=false` restores the old chain until phase 6 |

## 6. Decisions confirmed

Confirmed by you:
1. Proposal expiry stays at 600 seconds. Expired confirmations are rejected and a fresh availability check is required (phase 3).
2. `SUMMARIZER_REQUEST_TIMEOUT` is deleted (verified unused) and replaced by timeout handling that is used (phase 4).
3. Phase 6 reuses the existing `rag/` embedder and store, with authorization and isolation enforced before results reach the model, and SQL for exact IDs and names.
4. Any related, authorized doctor may edit allergy records regardless of who created them, with a complete audit trail, a required reason for deletion, and deleted records kept in history.
5. A deletion reason must be at least 5 characters.
6. Any doctor related to the patient can view the complete allergy history.
7. Allergy history rows are never permanently deleted. Deleted entries stay for audit and leave the active list.
8. The overall assistant deadline stays at 270 seconds. Individual model calls keep bounded timeouts, and the doctor sees a loading state and a clear timeout message.
9. The allergy history clearly shows who created, edited or deleted a record, with timestamps and deletion reasons.

Still assumed (tell me if you want it different):
- Edits do not require a reason, but are always attributed and logged.
- Patients cannot see the allergy history or deletion reasons.
- Any retention policy for audit history is a separate, later decision.

Plan changes I made while applying your answers:
- Allergies and report cards now load from their own endpoints instead of inside the summary response, so they stay visible when the AI summary is slow or times out.
- A timeout now returns its own error (`SUMMARY_TIMEOUT`, 504) so the page can show a timeout message instead of a generic failure.

## 7. Checkpoint and upload plan (handoff)

- Checkpoints: one per phase, named `backend-checkpoint-N`, `frontend-checkpoint-N`, `root-config-checkpoint-N`, plus an updated `BACKEND_HANDOFF.md` after each.
- Next chat, upload: this plan, `Assistant_Agent_Flow.html`, the current backend, frontend and root-config checkpoint zips, `Final-Year-Project-source.zip`, and the `medical-assistant/` folder if it is not inside the source zip.
- Suggested first request: "Do Phase 0 and Phase 1 from the plan."
