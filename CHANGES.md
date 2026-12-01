# CityHospital – fixes (cancel/preview, empty PDF, doctor QR)

Search the code for `CHANGED` / `NEW:` comments to find every edit.

## 1. Cancel / edit at any time + Preview button
| File | What changed |
|---|---|
| `backend/app/services/patient_portal.py` (~line 19, `editable()` ~line 183) | Removed `CHANGE_CUTOFF_HOURS = 2` and the time check. A visit is editable/cancellable while it is active (pending/confirmed), still `scheduled`, and not checked in. This one function drives `can_edit`, `can_cancel`, the `PATCH /appointments/{id}` and `POST /appointments/{id}/cancel` endpoints. |
| `backend/tests/test_booking_rules.py` | Old test `test_edit_and_cancel_cutoff_two_hours` replaced by `test_edit_and_cancel_allowed_at_any_time_before_checkin`. |
| `frontend/src/pages/patient/PatientAppointments.jsx` (`AppointmentRow`, new `AppointmentDetails`) | "Preview" had no handler (dead button). It now toggles an inline details panel. |
| `frontend/src/i18n/en.js` (`patient.appointments`) | Added `hidePreview` and `details.*` strings. |

## 2. Empty PDF in the print dialog / saved PDF
| File | What changed |
|---|---|
| `frontend/src/components/doctor/print/printWindow.js` | Whole document written in ONE `document.write` (no "Preparing…" then `innerHTML` swap). Google Fonts link no longer blocks rendering. `print()` waits for load -> fonts (max 1.5 s) -> 2 animation frames, runs once. Added an on-screen "Print / Save as PDF" button (hidden in print). |
| `frontend/src/components/doctor/print/doctor-print.css` | Page height 1122px -> 1120px (cannot spill to a 2nd page), `html,body` margin reset, print-only rules, toolbar styles, QR styles. |
| `frontend/src/components/patient/print/PrintShell.jsx` | Removed `.print-page * { break-inside: avoid }` (known cause of empty preview in Chromium/Brave). Page box is now slightly shorter than the paper. Button and `?autoprint=1` both wait for fonts + 2 paints. |

## 3. QR codes in the doctor portal documents
| File | What changed |
|---|---|
| `frontend/src/components/doctor/print/PrescriptionPrint.jsx` (~line 88) | Placeholder `<div>QR</div>` replaced by `QRCodeSVG` using `buildPrescriptionQrValue({ rxNo })` – same value as the patient portal (`cityhospital:prescription:<rx_no>`). Draft previews show a dashed "DRAFT no QR" box. |
| `frontend/src/components/doctor/print/PatientProfilePrint.jsx` (~line 73) | New QR (`cityhospital:patient:<id>`). |
| `frontend/src/utils/qr.js` | New `buildPatientQrValue`. |
| `frontend/src/components/doctor/print/doctor-print.css` | `.print-qr`, `.print-qr-draft`, `.print-qr--profile`. |

## Verification done
- Backend: `pytest tests` -> 205 passed. Frontend: `npm test` 38 passed, `vite build` OK.
- Printed the doctor prescription, draft, patient profile, and the patient token/prescription pages to PDF in headless Chromium: 1 page each, content present; both QR codes decoded back to the expected values.
- NOT verified: Brave's own print dialog on your machine (see the note in the chat reply).

# Phase 5 (patient records in the chat) and test fixes (29 Nov 2026)
| File | What changed |
|---|---|
| `backend/app/api/v1/routes/doctor_allergies.py` | `report_card()` used `db.scalars()` on a 3-column select; now `db.execute()` |
| `medical-assistant/backend/app/summarizer/pipeline.py` | Docstring no longer contains the word `no_timeout` (a test forbids it in the source) |
| `frontend/src/pages/doctor/DoctorPatientProfile.jsx` | Allergies card + Edit allergies button using `AllergyEditor` |
| `medical-assistant/backend/app/hospital_connector.py` | `lab_reports`, `lab_report`, `prescriptions`, `allergies` (patient id from the server, ready reports only, no file bytes, no allergy history) |
| `medical-assistant/backend/app/records.py` (new) | Three lab rules, wording in 3 languages, texts for reports, prescriptions, allergies |
| `medical-assistant/backend/app/tools.py` | 4 record tools (portal mode only), `record_reply`, rules text, `FACT_TOOLS` |
| `medical-assistant/frontend/src/components/RecordCards.jsx` (new), `EmbeddedMessage.jsx`, `lib/portalBridge.js` | `lab_report` card with View report image button, `openReportImage` |
| `frontend/src/utils/assistantBridge.js`, `pages/dashboards/PatientChat.jsx` | `medical-assistant-open-report` message: whole number above 0 only, opens the radiology report page |
| Tests | `test_records.py` (27), `assistantBridge.test.mjs` (+2), `e2e/assistant_lab_report_check.py` |

## Phase 6 part 1: record search by meaning (agent plan)
| File | What changed |
|---|---|
| `medical-assistant/backend/app/rag/records_store.py` (new) | Two Chroma collections (patient records, doctor directory), patient filter required, hit owner re-checked, id detector |
| `medical-assistant/backend/app/record_search.py` (new) | Search service: id refusal, database re-check of every hit, text built from database rows, counts-only logs |
| `medical-assistant/backend/app/record_sync.py` (new) | `python -m app.record_sync`: Postgres to vectors, removes vectors of records no longer visible |
| `medical-assistant/backend/app/hospital_connector.py` | `searchable_records`, `verify_records`, `only_ids` on `lab_reports` / `prescriptions` |
| `medical-assistant/backend/app/tools.py`, `api.py`, `core.py`, `records.py` | Tools `search_my_records`, `search_doctors`; settings `RECORD_SEARCH_*`; wording in 3 languages (Urdu drafts) |


## Phase 6b (29 Nov 2026): the old rule chain is removed, the agent is the chat
| File | What changed |
|---|---|
| `medical-assistant/backend/app/api.py` | Deleted `no_data_for`, `connector_reply`, `recommend_reply`, `classify_intent`, `connector_intent_by_rules`, `pick_doctors`, `requested_day`, `build_connector_reply`, the word lists, the local `pending_booking` branch and the old record/triage branches of `send_message` (1010 -> about 720 lines). `send_message` now: save, detect language, `agent_reply` (or `triage_reply` when `AGENT_ENABLED=false`), save. Kept `doctor_matches` (standalone doctors table, used by the `find_doctors` tool), `doctor_list`, `find_patient_facts`. |
| `medical-assistant/backend/app/portal_flow.py` | 613 -> 284 lines: removed the parser and state machine (`handle`, `step`, `match_appointments`, `parse_day` ...). Kept wording tables, `issue_action`, `build_outcome`, `is_yes` / `is_no`. |
| `medical-assistant/backend/app/recommend.py`, `tests/test_recommend.py`, `tests/test_connector_chat.py` | Deleted. |
| `app/core.py`, `docker-compose.yml`, `.env.example`, `DOCKER.md`, `RUN_STEPS.md` | `AGENT_ENABLED` default is now true. false = triage-only. |
| `app/llm.py` | `ModelOutputRejected` (Groq 400 `json_validate_failed`); error text now includes Groq's short error code, never the message. |
| `app/agent.py` | A provider-rejected JSON counts as malformed output (one retry). New optional `review` hook: one re-ask when a plain answer promised a lookup but no tool ran (spike case `orthopedic`). Ceiling is now AGENT_MAX_STEPS + 2 model calls. |
| `app/tools.py`, `app/proposals.py` | `tool_review_note`; new `propose_cancel_all` tool and `cancel_all` proposal (the old "cancel all" lived only in the removed parser). |
| `spike/agent_spike.py` | Passes the same `review` hook as the chat. |
| tests | `test_portal_flow.py` rewritten for the agent (12 tests); new agent tests for rejected JSON and the re-ask; `test_send_message.py`, `test_agent_guards.py`, `test_agent_config.py`, `test_rag_vector.py` updated. Assistant suite: 253 pass. |

## Phase 6b follow-up (30 Nov 2026): fixes from the first live browser test
`llm.py` (Groq failure logging, one wait on a short rate limit, `fallback_timeout`), `core.py` (`CHAT_FALLBACK_TIMEOUT_SECONDS`), `api.py` (`turn_lock`: one turn at a time per conversation), `tools.py` (re-ask on an unverified clock time and on "Shall I book"), 4 new tests (257 pass).

- llm.py: recover from Groq 400 json_validate_failed (failed_generation recovery, one retry without json_mode, no slow Ollama fallback for chat turns). Suite: 268 passed.
- llm.py: switch across GROQ_FALLBACK_MODELS on any Groq failure; Ollama fallback off by default (OLLAMA_FALLBACK_ENABLED). 268 passed.
- 12-hour AM/PM display; server 'no free slots' message when cards have none.
- GROQ_DEBUG_LOG=true logs the rejected model output on json_validate_failed (debug only).
- llm.py: tool_use_failed recovery (native tool call -> app protocol); fallback models default changed. 270 passed.
- Groq: qwen output capped at 800 tokens (free plan allows 1000 output tokens/min). 270 passed.

## Full history summary redesign
- `HistoryOverviewCards.jsx` (`HistorySummaryCard`): new labelled-row layout (170px label column, chips, dashed "Not documented" chips, teal top border, solid Regenerate button) for all four formats (problem-based, timeline, narrative, sections).
- `utils/historySummaryParse.js`: turns the generated text into rows per format; unknown text falls back to a single row. Tests in `frontend/tests/historySummaryParse.test.mjs`.
- New `doctor.overview.rows.*` labels in en / ur / doctorUr. No backend change.
