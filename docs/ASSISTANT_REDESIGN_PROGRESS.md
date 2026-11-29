# Medical assistant redesign - progress

Search the code for `NEW:` / `reply_to` to find the edits.

## Step 1 - chat window (DONE, not yet run in a browser)
Assistant frontend (`medical-assistant/frontend/src`)
- `App.jsx` split: `components/{StandaloneChat,SummaryView,NavButton,Glyph,EmbeddedChat,EmbeddedMessage,HistoryList,ConnectedPill,ClarifyChip,ReplyChip}.jsx`, `hooks/{useChat,useModelStatus}.js`, `lib/{api,i18n,language}.js`.
- Embedded mode (`?embed=cityhospital`) draws only the history card + chat card. Standalone page is unchanged (original chat code moved verbatim into `StandaloneChat.jsx`).
- `StructuredReply.jsx`: new props `bare`, `hideFollowUp` (follow-up question is now the dashed clarify chip). Full redesign is step 2.
- `tailwind.config.js`, `index.html`: DM Sans / Urdu font and portal colours; DM Sans only applied inside the iframe.
- Small EN/Urdu dictionary in `lib/i18n.js` (Urdu wording is a draft: please review).
Assistant backend: `reply_to` column on messages (`db.py`), `reply_to` accepted/saved/returned in `api.py`, passed to the model as a system note.
Portal frontend: `PatientChat.jsx` (title + subtitle above iframe, iframe fills page, language sent on load and on change), `PatientLayout.jsx` (EN | اردو toggle top-right), `i18n/en.js` + `ur.js` (`patient.assistant.*`).
Portal backend: `reply_to` on `ChatMessage` model, `SendMessage` schema, route forwards it, migration `v010_chat_reply_to.py` registered in `main.py`.

## Owner decisions received (2026-11-28)
- Reply chip: approved as built (tap the dashed question chip -> "Replying to" chip above the input -> `reply_to`).
- New chat: server conversation only on first message: approved as built.
- Height: wants dynamic/responsive iframe sizing instead of `100vh - 216px`, no double scrolling, chat scrolls internally, works on desktop/tablet/mobile, verified in a running browser. **TODO** (currently still the fixed estimate).
- Language: NO language switching for chatbot. Detect every message (Urdu / Roman Urdu / English / mixed) and reply in the same style; context kept across switches. Layout stays English + left-to-right; no RTL for the app.
  - Done in step 1 follow-up: iframe is always LTR with English labels; the portal language message is ignored; each message uses `dir="auto"` and the Urdu font only when it contains Urdu script.
  - **TODO (backend)**: `language_of()` in `medical-assistant/backend/app/api.py` handles Urdu / Roman Urdu / English per message but not mixed Urdu+English, and uses a short Roman-Urdu word list. Improve with the step-2 model classifier, then test all four cases.
- Steps 2, 3, 4 approved in order; tests, README, handoff file and checkpoint zip after each step; final full test run and production build.

## RESOLVED (owner, 2026-11-28)
- Edit/cancel: allowed ANY time before check-in (matches current backend and `CHANGES.md`). No backend change. The chatbot just follows the backend; ignore the "2 hours" line in decision 7.
- EN | اردو toggle: REMOVED from `PatientLayout.jsx`; `PatientChat.jsx` no longer sends language to the iframe.

## Step 2 - NOT STARTED: amber banner, cause bars, model intent classifier
## Step 3 - NOT STARTED: hospital connector (doctors, slots, hospital info)
## Step 4 - NOT STARTED: book / edit / cancel in chat

## Not verified
No npm/pip packages or network in the working environment, so nothing was built or run. Only Python files were compile-checked and JSX bracket-balance checked.

## Agent plan (MEDICAL_ASSISTANT_AGENT_IMPLEMENTATION_PLAN.md): Phase 0 and Phase 1 (29 Nov 2026)
Full details, baseline numbers and open questions are in `BACKEND_HANDOFF.md`.
- Phase 0 (done): `AGENT_ENABLED=false`, `AGENT_MAX_STEPS=4` (allowed 1-8), `AGENT_PROPOSAL_TTL_SECONDS=600` in `medical-assistant/backend/app/core.py`, `docker-compose.yml`, `.env.example`, `DOCKER.md`. Nothing reads `AGENT_ENABLED` yet; the old chat is unchanged.
- Phase 1 (loop done, spike and portal guard still open): new `medical-assistant/backend/app/agent.py` (JSON loop, schema validation, one retry, step cap, logs without patient text), tests in `tests/test_agent.py` and `tests/test_agent_config.py`. `api.py` does not import it yet.

## Agent plan: Phase 1 guard and Phase 2 (read-only agent) (29 Nov 2026, second chat)
Details in `BACKEND_HANDOFF.md`.
- Owner decisions: lab `ready` guard = service function `mark_report_ready()` (option B); patient-record tools only when `portal_on`; `AGENT_PROPOSAL_TTL_SECONDS` limited to 30-600.
- Portal: new `backend/app/services/lab_reports.py` (`mark_report_ready`, `ReportNotReadyError`) and `backend/tests/test_lab_reports.py` (10 tests). No route calls it yet because no route sets `ready`.
- Assistant: new `app/tools.py` (find_doctors, get_slots, next_slots, get_hospital_info, my_appointments, card assembler); `api.py` `send_message` runs the agent when `AGENT_ENABLED=true` (old chain untouched when false); `EmbeddedMessage.jsx` shows doctor cards under a triage card. Tests: `test_tools.py`, `test_agent_guards.py`.
- Not run: e2e scripts, frontend build, the model spike. Not updated: the two e2e scripts named in the plan.

## Agent plan: spike fixes and Phase 3 (booking tools) (29 Nov 2026, third chat)
Details in `BACKEND_HANDOFF.md` ("THIRD CHAT").
- Spike fixes applied (prompt rules in `tools.AGENT_RULES` plus a server guard `ungrounded_facts`); spike script now has 22 cases and more checks. **The real Groq re-run was not possible here (no network): run it and send `spike_report.json`.** Ollama stays skipped.
- Phase 3 done in backend code: `app/proposals.py`, `propose_book` / `propose_reschedule` / `propose_cancel` (portal mode only), confirmation decided by the server (typed yes / no or the fixed message `Confirm proposal <id>`), 600 s expiry on the server clock, `used` flag set before the portal action is issued. 22 new tests; 148 assistant tests pass.
- Not done: Confirm button in the frontend (typed yes works), e2e run, frontend build, portal tests, `test_rag_vector.py`.

## Agent plan: Phase 4 (allergies and the doctor summary) (29 Nov 2026, fourth chat)
Details in `BACKEND_HANDOFF.md` ("FOURTH CHAT"). Code and tests written for the portal (allergy tables, audit trail, routes, report cards, relaxed lab access, summary timeout 504), the assistant (whole-record summary, allergies, report numbers, no file bytes, deadline) and the doctor frontend (allergy editor, report cards, summary states, PDF preview). Not run (no network or packages here) except 5 node tests. No Edit allergies button on the patient profile page yet.

## Agent plan: Phase 5 (records and report image in the chat) (29 Nov 2026, fifth chat)
Code, tests and e2e done (details in `BACKEND_HANDOFF.md`, "FIFTH CHAT"). The text the patient reads for a record is built from database rows in `app/records.py`, never from model text. Not done: real-model spike re-run, Urdu / Roman Urdu review, Phase 6.

## Agent plan: Phase 6, part 1 (record search with isolation) (29 Nov 2026, sixth chat)
Details in `BACKEND_HANDOFF.md` ("SIXTH CHAT"). New: `app/rag/records_store.py`, `app/record_search.py`, `app/record_sync.py`, tools `search_my_records` and `search_doctors` (off by default, `RECORD_SEARCH_ENABLED`), connector `searchable_records` / `verify_records`, 48 tests in `tests/test_record_search.py`. NOT done: removing the old rule chain (the plan requires a clean full run with the agent on first).

## Agent plan: Phase 6b (remove the old chain) (29 Nov 2026, seventh chat)
Old rule chain and `recommend.py` removed, `portal_flow` parser removed, agent is the default. "Cancel all" now goes through the `propose_cancel_all` tool. Details in `BACKEND_HANDOFF.md` ("SEVENTH CHAT").
