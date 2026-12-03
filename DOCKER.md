# Running CityHospital with Docker

One command starts everything:

```bash
docker compose up --build
```

(or double-click `start-windows.bat` / run `./start.sh`). Stop with `Ctrl+C` or `docker compose down`.

## The three containers

| Container | What it runs | Ports |
|---|---|---|
| `db` | PostgreSQL with two databases: `cityhospital` (project) and `medical_assistant` | 5434 (optional, for DB tools) |
| `api` | Both FastAPI servers: CityHospital API and Medical Assistant API | 8000, 8010 |
| `web` | Both frontends: CityHospital app and Medical Assistant app | 5173, 5174 |

Open **http://localhost:5173**.

## How the Medical Assistant is connected

- **Patient portal:** the patient chat page embeds the Medical Assistant app (served on 5174) in an iframe and passes it the signed-in patient's session. Chat requests go to the CityHospital API, which calls the assistant inside the `api` container.
- **Doctor portal:** "View Medical History" calls the CityHospital API, which asks the assistant's clinical summarizer for a summary. The summarizer reads the patient's records from the `cityhospital` database, and stores the summary in the `medical_assistant` database.

## Configuration

Secrets go in `backend/.env` (never commit it): `SECRET_KEY`, `GROQ_API_KEY`, `SMTP_*` for password-reset email, `SEED_*` for the first admin/doctor.

Assistant agent settings (all optional, in the root `.env`): `AGENT_ENABLED` (default `true` since phase 6b; `false` = triage-only mode: one model call, no tools, so no doctors, hospital facts, records or booking), `AGENT_MAX_STEPS` (default 4, allowed 1-8), `AGENT_PROPOSAL_TTL_SECONDS` (default 600; used from the booking phase).
You do **not** need to set database addresses there. `docker-compose.yml` sets them for the containers.

The Ollama fallback model is optional and runs on the host computer, not in Docker. The assistant uses it only when every Groq model has failed.

1. Check the model name: `ollama list` (for example `gemma3:4b`). Put exactly that name in the root `.env` as `OLLAMA_MODEL`, and set `OLLAMA_FALLBACK_ENABLED=true`.
2. Make Ollama reachable from Docker. On Linux the Ollama service listens only on 127.0.0.1 by default, so the container cannot reach it:
   ```bash
   sudo systemctl edit ollama      # add the two lines below, save, then: sudo systemctl restart ollama
   [Service]
   Environment="OLLAMA_HOST=0.0.0.0"
   ```
   (Without systemd: `OLLAMA_HOST=0.0.0.0 ollama serve`.) Ollama has no login, so keep the firewall on and do not expose port 11434 to other networks.
3. Check from the container: `docker compose exec api python -c "import urllib.request as u; print(u.urlopen('http://host.docker.internal:11434/api/tags', timeout=5).read()[:200])"`
4. Test the fallback: put a wrong `GROQ_API_KEY` in `backend/.env`, restart (`docker compose up -d`), send a chat message. The reply shows `fallback_used: true` and `docker compose logs api` shows `groq_failed`. Restore the real key afterwards.

Optional: `OLLAMA_NUM_CTX` (default 8192), `OLLAMA_KEEP_ALIVE` (default 30m), `OLLAMA_CONNECT_TIMEOUT_SECONDS` (default 3), `CHAT_FALLBACK_TIMEOUT_SECONDS` (default 60). The per-message meaning check (`model_understanding`) never uses the local model, to avoid adding minutes of waiting; the chat answer, summaries and the other model calls can.

## Useful commands

```bash
docker compose logs -f api          # API logs (both servers)
docker compose exec db psql -U cityhospital -l     # list the two databases
docker compose down -v              # stop and DELETE the databases
```

If you already ran this project with an older compose file, run `docker compose down -v` once so the database volume is recreated with both databases. (The `api` container also creates a missing `medical_assistant` database on startup.)

If you open the app from another computer, set `VITE_API_URL` and `VITE_MEDICAL_ASSISTANT_FRONTEND_URL` (see `.env.example`) to that computer's address and rebuild.

Summary timeouts (optional, root `.env`): `SUMMARY_TIMEOUT_SECONDS` (portal wait, default 300, allowed 30-600) and `SUMMARIZER_DEADLINE_SECONDS` (assistant stops the whole summary here, default 270, allowed 30-590). Keep the deadline below the portal wait. A deadline hit returns HTTP 504 and the doctor page shows a timeout message with Retry.

Record search (optional, root `.env`, phase 6): `RECORD_SEARCH_ENABLED` (default `false`), `RECORD_SEARCH_MAX_RESULTS` (1-10, default 5), `RECORD_SEARCH_MIN_SCORE` (0-1, default 0). Turning it on needs the e5 model and an index: run `python -m app.record_sync` inside the assistant container after the first start and then on a schedule.
