# Medical Assistant

A standalone React and FastAPI application with two workflows:

- **Patient chat:** saved conversations, symptom and general medical questions, doctor availability, appointment requests, and patient-specific record lookups. Chat supports English, Urdu script, and Roman Urdu. Medical model replies can include a structured assessment card; greetings and other non-medical messages use a short text reply.
- **Clinical summarizer:** uploads a patient record and displays a grounded summary in ten labeled fields for clinician review.

The backend uses GroqCloud with the `openai/gpt-oss-120b` model. If Groq reports a token/context limit or returns a response cut off by the token limit, it tries the configured Ollama model. Ollama must be installed and running locally to use this fallback. The model status is shown in the interface and at the health endpoint.

### Groq token limits (free tier)

Every Groq model on the free tier allows 8,000 tokens per minute, and a single request (prompt **plus** `max_completion_tokens`) larger than that is refused with HTTP 413. The backend keeps every chat turn inside that limit (`app/token_budget.py`, `app/llm.py`):

- Each request is fitted under `GROQ_TPM_LIMIT - GROQ_TOKEN_MARGIN` (8000 - 500). If it is too big, the oldest chat turns go first, then tool results, then extra notes, and only last the start and end of the patient's newest message are kept.
- Groq's `x-ratelimit-*` response headers are remembered per model. A request that would not fit the current minute waits for the window to refill (up to 20 s) or goes straight to the next model in `GROQ_FALLBACK_MODELS`.
- A 413 shrinks the request and resends it once or twice; it is never resent at the same size.
- A patient message longer than `LONG_MESSAGE_TOKENS` (default 500) is condensed once by the model (in chunks for very long text) before the agent runs. The original message is stored and shown unchanged, and the emergency word lists still read all of it.
- Only the last `CHAT_HISTORY_MESSAGES` (default 6) chat messages are sent, each cut to 700 characters.
- A symptom assessment is one model call with no tools: the server attaches the doctors for the recommended specialty and any MedlinePlus evidence itself.
- If every Groq model is still over its limit, the patient is told to resend in about a minute instead of "model unavailable".

Messages up to 12,000 characters are accepted.

## Requirements

- Python 3.11 or newer
- Node.js and npm
- A GroqCloud API key, or a local Ollama installation with a model available

## Setup

Run these commands from the repository root:

```bash
python3 -m venv medical-assistant/.venv
source medical-assistant/.venv/bin/activate
pip install -r medical-assistant/backend/requirements.txt
cp medical-assistant/.env.example medical-assistant/.env
```

Edit `medical-assistant/.env` and add your Groq key:

```dotenv
GROQ_API_KEY=your_groq_api_key
```

Keep `.env` private; it is ignored by Git. You can instead configure settings as environment variables. `GROQ_API_KEY` may be left empty when using Ollama directly. Set `OLLAMA_BASE_URL` and optionally `OLLAMA_MODEL`; if the model name is empty, the first locally installed Ollama model is selected.

The standalone default SQLite file is `medical-assistant/data.sqlite3`. It is created automatically when the backend starts. `MEDICAL_ASSISTANT_DB` can point to another SQLite file. Set `MEDICAL_ASSISTANT_DATABASE_URL` to store service records in PostgreSQL instead; the CityHospital integration can point it at the same database used for patients and chatbot usage.

## Run the application

### Run the complete CityHospital stack with Docker

From the repository root, create the two private environment files if they do not exist, then start the Compose project:

```bash
cp backend/.env.example backend/.env
cp medical-assistant/.env.example medical-assistant/.env
# Add a GroqCloud key to backend/.env if you want to use Groq.
docker compose up --build
```

This starts PostgreSQL, the CityHospital API and frontend, and this Medical Assistant API and frontend as separate containers. Ollama runs on the host and must have the model named by `OLLAMA_MODEL` installed. Open the standalone assistant at <http://localhost:5174>; its API docs are at <http://localhost:8010/docs>. The CityHospital app is at <http://localhost:5173>. Run `docker compose down` to stop the stack; `docker compose down -v` also deletes the database volume. See the root README for configuration details.

### Run only the Medical Assistant manually

Start the backend in one terminal from the repository root:

```bash
source medical-assistant/.venv/bin/activate
cd medical-assistant/backend
uvicorn app.main:app --reload --port 8010
```

Start the frontend in a second terminal from the repository root:

```bash
cd medical-assistant/frontend
npm install
npm run dev
```

Open <http://localhost:5174>. Vite forwards `/api` requests to the backend on port `8010`. The FastAPI interactive documentation is at <http://localhost:8010/docs>. Keep both terminals running while using the app.

### Use the existing frontend inside CityHospital

CityHospital embeds this same frontend for signed-in patients at its `/patient` route. In embedded mode, the frontend receives the authenticated patient session from CityHospital and routes conversation create, load, and send requests through CityHospital's `/api/v1/chat/sessions` API. CityHospital then enforces patient ownership, applies its current model and fallback settings, stores usage in its PostgreSQL database, and updates the admin Knowledge Base. The standalone workflow above continues to use this service's direct API and local demo patient reference; those direct requests do not update CityHospital usage totals.

To use embedded mode locally, also run CityHospital's API on port `8000` and frontend on port `5173`. Register or sign in with a **Patient** account and open `/patient`. The Medical Assistant frontend URL defaults to <http://localhost:5174>; CityHospital can override it with `VITE_MEDICAL_ASSISTANT_FRONTEND_URL`. Keep API keys on the backend; the browser receives only the signed-in patient's CityHospital access token for authenticated chat calls.

To migrate existing standalone SQLite records into PostgreSQL, set `MEDICAL_ASSISTANT_DATABASE_URL`, install the backend requirements, and run `../.venv/bin/python -m scripts.migrate_sqlite_to_postgres` from `medical-assistant/backend`. This copies conversations, messages, patient records, doctors, appointments, and summaries; it refuses to duplicate rows into non-empty tables.

To build the frontend for serving from FastAPI, run `npm run build` in `medical-assistant/frontend`. When `frontend/dist` exists, the main FastAPI app serves those static files.

## Optional separate API services

The chat and summarizer APIs can run as separate services. Start each command from `medical-assistant/backend` with the virtual environment active:

```bash
uvicorn app.chat_service:app --reload --port 8011
uvicorn app.summarizer_service:app --reload --port 8012
```

The chat service exposes chat, doctor and patient-record integrations, and health routes. The summarizer service exposes summary and health routes. Both use the configured SQLite database.

## Chat and appointment behavior

> **Phase 6b (29 Nov 2026):** the rule chain described in this section was removed. Every chat turn now goes through the agent (`app/agent.py`, `app/tools.py`); `AGENT_ENABLED=false` is triage-only mode. The text below describes the behaviour the patient sees; the wording of the typed-booking parser ("book at once without yes") is superseded: the agent proposes, the patient replies yes, and the portal books.


Medical questions and symptom descriptions go to the medical assistant model. Replies are returned as plain text in `answer` and may also include a `structured` object for rendering symptoms, a short condition description, possible causes, quick tips, and an emergency level. Greetings, nonsense, and off-topic prompts receive a short polite text reply. Replies follow English, Urdu, or Roman Urdu based on the patient's message.

Appointment and doctor availability requests use the doctors table. A booking request proposes an available slot and asks for confirmation; the appointment is created only after the patient confirms. Patient-specific report or prescription questions use records added through the patient-record integration. The project starts with no doctor schedules or patient records, so these must be provided before those data-backed requests can return relevant information.

## API routes

All routes use the `/api/v1` prefix.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Groq and Ollama connectivity and model status |
| `POST /chat/sessions` | Create a patient conversation |
| `GET /chat/sessions?patient_id=...` | List a patient's conversations |
| `GET /chat/sessions/{conversation_id}?patient_id=...` | Load conversation messages, including saved structured replies |
| `POST /chat/sessions/{conversation_id}/messages` | Send a message; response includes `answer`, `language`, `structured`, provider, model, timing, and usage |
| `POST /integrations/patient-records` | Add patient-specific source material |
| `POST /integrations/doctors` | Add or update a doctor and available slots |
| `POST /summaries` | Upload a record and create a summary |
| `GET /summaries/{summary_id}` | Retrieve a saved summary |

### Integration examples

Create a conversation:

```json
{"patient_id":"hospital-patient-123"}
```

Add a patient record:

```json
{"patient_id":"hospital-patient-123","category":"prescription","content":"Prescription dated 2026-09-12: take medicine X as written by Dr. A.","metadata":{"source":"prescription-456"}}
```

Add a doctor and appointment slots:

```json
{"id":"doctor-18","name":"Dr. Ayesha Khan","specialty":"Cardiology","hospital":"City Hospital","availability":["2026-11-02 10:00","2026-11-02 11:30"]}
```

Integration requests require the matching API scope when `MEDICAL_ASSISTANT_API_KEYS` is configured.

## Clinical summaries

### Integrate the summarizer in any app

Run `uvicorn app.summarizer_service:app --port 8012` and call the scoped endpoint with an `X-API-Key` when keys are configured. It accepts CityHospital data by patient ID:

```bash
curl -X POST http://localhost:8012/api/v1/summaries/by-patient -H 'Content-Type: application/json' -d '{"patient_id":"42","doctor_id":"7"}'
```

Or provide records without sharing a database:

```bash
curl -X POST http://localhost:8012/api/v1/summaries/by-patient -H 'Content-Type: application/json' -d '{"patient_id":"external-42","documents":[{"name":"record.txt","content_type":"text/plain","content_base64":"..."}]}'
```

Both return `id`, cache and source metadata, plus `fields` with: `patient_overview`, `chief_complaint`, `medical_history`, `surgical_history`, `medications`, `allergies`, `family_history`, `social_history`, `vitals_and_results`, and `assessment_and_plan`.

The summarizer accepts text-based PDFs and UTF-8 text, CSV, or JSON files up to 15 MB. Image-only PDFs need OCR before upload. The backend asks the model to use only facts stated in the source and returns these ten fields:

1. Patient overview
2. Chief complaint
3. Medical history
4. Surgical history
5. Medications
6. Allergies
7. Family history
8. Social history
9. Vitals and results
10. Assessment and plan

Fields without documented information are marked as not documented. Review summaries against the source record before using them in care.

## API keys and configuration

For local development, an empty `MEDICAL_ASSISTANT_API_KEYS` allows API requests without a key. To require scoped keys, set entries in `medical-assistant/.env` using this format:

```dotenv
MEDICAL_ASSISTANT_API_KEYS=chat-secret=chat:read|chat:write,records-secret=records:write,doctors-secret=doctors:write,summary-secret=summarizer:read|summarizer:write
```

Clients send the selected key in the `X-API-Key` header. Supported scopes are `chat:read`, `chat:write`, `records:write`, `doctors:write`, `summarizer:read`, and `summarizer:write`; `*` grants all scopes. Configure real secrets privately and never put them in frontend code or commit them. `MEDICAL_ASSISTANT_CORS_ORIGINS` is a comma-separated list; by default it allows the local frontend and backend origins. `MAX_MESSAGE_CHARS` and `MAX_UPLOAD_MB` configure request limits.

## Current limits and deployment notes

- This is a separate API service with a standalone demo workflow. Standalone mode can use SQLite; CityHospital embedded mode authenticates the patient and can share PostgreSQL for assistant data, while CityHospital owns chatbot settings and usage records.
- In standalone mode, patient references and conversation IDs do not authenticate users. The frontend creates a local patient reference for demonstration, while the API checks that a conversation belongs to the supplied patient reference. Do not use that standalone mode with real patient records without adding authentication and access controls.
- Doctor schedules and appointment bookings are stored in the configured database (SQLite for standalone use or PostgreSQL when configured). A live deployment should use the hospital's authoritative scheduling system so external bookings and availability are reflected.
- The summarizer UI is a clinician workflow, but this standalone project does not authenticate clinicians. Protect it behind an authenticated host application or gateway before deployment.
- The assistant provides general information and decision support, not a diagnosis. For an emergency, contact local emergency services.


## Reply card and language (step 2)
- `structured.possible_causes` is now a list of `{name, percent}`. `percent` is the model's rough estimate (0-100, total at most 100, `null` for older saved replies that were plain strings). The embedded chat draws them as bars with a "Rough estimates only" note.
- The banner shows the level and reason from the model, plus a line the app adds itself: the hospital number (`emergency_number`, else `phone`, read from the portal's `GET /patient/hospital`) and 1122. The model is told never to write phone numbers.
- Language is detected for every message by word counts (`language_of`): Urdu script, Roman Urdu, English, and for mixed messages whichever style has more words. Only a close call goes to the model (`detect_language`); if the model fails, the word-count result is used.


## Hospital connector (step 3)

> **Phase 6b (29 Nov 2026):** the rule chain described in this section was removed. Every chat turn now goes through the agent (`app/agent.py`, `app/tools.py`); `AGENT_ENABLED=false` is triage-only mode. The text below describes the behaviour the patient sees; the wording of the typed-booking parser ("book at once without yes") is superseded: the agent proposes, the patient replies yes, and the portal books.

- `app/hospital_connector.py` reads doctors, free slots and hospital info from the CityHospital database by SQL (read-only). Set `HOSPITAL_DATABASE_URL` (or `SUMMARIZER_DATABASE_URL`) in `medical-assistant/.env`. Leave it empty to turn the connector off: the old flow is then used unchanged.
- Slot rules are copied from the portal (`backend/app/services/availability.py`, `patient_portal.py`). Change both places if the portal rules change.
- Doctor / availability and hospital-info questions return `structured.type` `doctors` or `hospital`; the embedded chat draws them as cards. "Book now" and slot chips are disabled unless the portal bridge is on (step 4).
- The assistant's own local booking (`/integrations/doctors`, "yes" to confirm) is unchanged.

## Book / change / cancel in the chat (step 4)

> **Phase 6b (29 Nov 2026):** the rule chain described in this section was removed. Every chat turn now goes through the agent (`app/agent.py`, `app/tools.py`); `AGENT_ENABLED=false` is triage-only mode. The text below describes the behaviour the patient sees; the wording of the typed-booking parser ("book at once without yes") is superseded: the agent proposes, the patient replies yes, and the portal books.

The portal does every real write; the assistant only talks and relays.
1. The patient types a request. Booking needs a doctor NAME (e.g. "Book Dr. Sana Malik on 2026-11-30 at 10:30", or tap a slot chip, which sends exactly that sentence). A specialty alone still shows doctor cards. "Cancel my appointment" / "reschedule my appointment" list the patient's own editable appointments and ask which one (reschedule keeps the same doctor).
2. The chat shows doctor, date, time and asks yes / no. Nothing is sent anywhere before "yes".
3. "yes" returns `structured.type = "portal_action"` with `action_id`, `action` (`book` | `reschedule` | `cancel`) and `params` (doctor / appointment id, date, time only). The embedded chat page asks the portal page (`postMessage`, origin + source checked both ways), the portal page calls its own `/patient/appointments` endpoints with the signed-in session (so the hospital backend applies every rule: 30-day window, max 3 upcoming, slot recheck, overlap, ownership, token), then the chat reports the outcome to `POST /chat/sessions/{id}/action-result` (through the portal, which reads the appointment from its own database).
4. The reply shows the portal's own appointment (doctor, date, time, room, token, booking no). If the portal refuses, the real code (e.g. `SLOT_UNAVAILABLE`) is shown with a readable reason and, for a taken slot, free times to choose from.
- On: messages that come through the portal proxy carry `portal_bridge: true` and `HOSPITAL_DATABASE_URL` is set. Off (standalone page, no connection): the old flow, including the local test booking, is unchanged. While on, the local test booking is not offered.
- Safety: an `action_id` can be answered once; unknown ids get 409; the assistant never sees or chooses a patient id for a write; a conversation re-opened from history never re-sends an action; if the portal does not answer within 30 s the chat says to check "My appointments" before trying again.
- Urdu / Roman Urdu wording in `app/portal_flow.py` (`TEXT`) is a draft: please have a native speaker review it.

## Patient records in the chat (phase 5)
With the agent on, the portal bridge present and the hospital database configured, the assistant can show the patient's own lab and radiology reports, prescriptions and allergies. The patient id comes from the portal, never from the model. The text is built from database rows in `app/records.py`: reports are shown with their report number (only `ready` reports; stored text, or a fixed "image only" line plus a View report image button, or "nothing to show yet"), prescriptions with their prescription number, allergies from the current rows ("no known allergies, recorded by Dr X" or "not recorded", never "you have no allergies"). Report images are never described by the model. File bytes, allergy history and deletion reasons are never read. The button asks the portal page to open `/patient/print/radiology-report?id=`; the portal checks ownership.

## Retrieval: multilingual-e5 + ChromaDB

Knowledge-base retrieval (`app/rag/retrieve.py`) uses `intfloat/multilingual-e5-small` embeddings and a persistent ChromaDB index, with the previous keyword matching kept as a logged runtime fallback. Setup, the indexing command, calibration and verification status are in [RAG_SETUP.md](RAG_SETUP.md).

## Record search by meaning (phase 6)

Phase 6b also removed `recommend.py`; the knowledge base (`rag/retrieve.py`, `knowledge_base.json`) is kept, unused by the chat for now, until you decide whether to delete it (plan section 3, Phase 6).
Off by default (`RECORD_SEARCH_ENABLED=false`). When on, with the agent on and the portal bridge present, two more tools exist: `search_my_records(query)` (the patient's own READY lab/radiology reports and prescriptions) and `search_doctors(query)` (public doctor directory). They are for vague descriptions only ("the report about my chest"). Exact numbers, ids and names (LAB-/RAD-/RX- numbers, booking numbers, a doctor's name) never reach the vector store; they use `list_my_lab_reports`, `get_lab_report`, `list_my_prescriptions` and `find_doctors`.

Isolation (all enforced in code and covered by `tests/test_record_search.py`): the patient filter is the server's verified patient number and an empty one is refused before any query; a patient id written by the model is dropped; the store returns ids and scores only (no record text is stored in Chroma); every hit is re-read from the hospital database and dropped unless it still belongs to the patient and is still visible (report `ready`, prescription present); the text shown comes from those database rows; patient records and the doctor directory are separate collections; allergies are never indexed (read live from SQL); logs hold counts only.

Index: `python -m app.record_sync` (both collections), `--patient N`, `--records`, `--doctors`, `--check`. Run it after deploy and on a schedule; vectors for deleted, hidden or no-longer-ready records are removed, and the per-hit database check covers the time in between. A record created after the last sync is simply not found by search (the exact-id tools still show it).
