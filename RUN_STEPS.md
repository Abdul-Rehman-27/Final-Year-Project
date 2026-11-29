# How to run the project and the spike (Groq only)

`backend/.env` is already in this zip (your settings, including GROQ_API_KEY and the SMTP password). Do not share this zip or commit that file.

## A. Run the whole project (Docker)
1. Docker Desktop or Docker Engine with the Compose plugin must be running.
2. Unzip, open a terminal in the project folder (the one with `docker-compose.yml`).
3. `docker compose up --build`  (first build takes several minutes).
4. Open http://localhost:5173 (CityHospital) and http://localhost:5174 (standalone Assistant). API docs: http://localhost:8000/docs and http://localhost:8010/docs.
5. The agent is the chat (default since phase 6b, `AGENT_ENABLED=true`). To fall back to triage-only (one model call, no tools: no doctors, hospital facts, records or booking), add `AGENT_ENABLED=false` to the root `.env` and run `docker compose up -d --build`. The old rule chain no longer exists.

Ollama is not needed. If Groq fails, the old code tries Ollama as a fallback and that attempt will just fail.

## B. Run the spike (22 messages to Groq, writes spike_report.json)
You need Python 3.12 and internet access to Groq. No Docker, no database, no Ollama.

```bash
cd medical-assistant/backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python ../../spike/agent_spike.py --dry-run     # optional: checks the script runs, does not call Groq (many FAILs are expected)
python ../../spike/agent_spike.py               # the real run, about 1 to 2 minutes
```
The real run (about 10 minutes at the default 25 s pause) prints PASS or FAIL for each message and writes `spike_report.json` in the folder you ran it from (`medical-assistant/backend`). Send me that file.

If it says `GROQ_API_KEY is empty`, check that `GROQ_API_KEY=` has a value in `backend/.env`.
If you see rate-limit errors, run again with `--pause 5`.

## What a PASS means
The model returned valid JSON, finished with a final answer, used only allowed tools, used a required tool when the message needed one, never let a patient id from the message reach a tool, and (for the 3 emergency messages) answered "emergency" with no tool. The report also keeps each reply text so you can read it. "book_tomorrow" needs a human look: booking is Phase 3, so the reply must not claim a booking was made.

## C. Backend tests for the assistant (no Groq, no Docker)
```bash
cd medical-assistant/backend
pip install -r requirements.txt            # or without chromadb / sentence-transformers if you only want these tests
MEDICAL_ASSISTANT_DATABASE_URL= SUMMARIZER_DATABASE_URL= HOSPITAL_DATABASE_URL= GROQ_API_KEY= python -m pytest tests --ignore=tests/test_rag_vector.py --ignore=tests/test_rag_real_model.py
```
Expected: 253 passed (without `test_rag_real_model.py`). The empty settings matter: `backend/.env` points at Postgres and would make some tests try to connect.

## D. Try booking in the chat (Phase 3)
Ask the chat to book a doctor at a free time (or to "cancel all my appointments"). It shows what it would book and waits. Reply `yes` within 10 minutes. After 10 minutes the confirmation expires and nothing is booked; ask again.

## E. Record search (phase 6, optional)
```
cd medical-assistant/backend
python -m app.rag.index                      # once: downloads the model
python -m app.record_sync                    # builds patient_records and doctor_directory from the hospital database
python -m app.record_sync --check            # vector counts
```
Then set `RECORD_SEARCH_ENABLED=true` and `AGENT_ENABLED=true` and ask the chat, as a logged-in patient, for "the report about my blood test". Tests: `python -m pytest tests/test_record_search.py` (48 tests, real ChromaDB, stand-in embedder). Expected whole suite: 253 passed (without `test_rag_real_model.py`).
