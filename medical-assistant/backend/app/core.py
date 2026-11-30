from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_FALLBACK_MODELS: str = "openai/gpt-oss-20b,qwen/qwen3.8-27b"   # comma list: tried in order when GROQ_MODEL fails (each Groq model has its own token limit)
    GROQ_DEBUG_LOG: bool = False     # True: log the model's rejected output (first 400 chars) on a 400 json_validate_failed. It can contain patient text: for local debugging only
    OLLAMA_FALLBACK_ENABLED: bool = False     # when False, a failed Groq call never goes to the local model (it is slow on CPUs)
    GROQ_REASONING_EFFORT: str = "low"      # only sent to openai/gpt-oss-* models ("low", "medium", "high"; empty = do not send). Low cuts the hidden reasoning tokens a lot: the free tier allows only 8000 tokens per minute
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = ""
    MEDICAL_ASSISTANT_DATABASE_URL: str = ""
    SUMMARIZER_DATABASE_URL: str = ""
    # NEW (step 3): CityHospital database for doctors / slots / hospital info (read-only). Falls back to the summariser URLs.
    HOSPITAL_DATABASE_URL: str = ""
    RECORD_SOURCE: str = "cityhospital"
    SUMMARIZER_MAX_CONTEXT_CHARS: int = 60000
    # Whole-summary deadline on the assistant. Must stay below the portal's wait (SUMMARY_TIMEOUT_SECONDS, default 300) so the
    # assistant stops spending model calls once the portal has given up. Bounded so a bad value cannot disable the limit.
    SUMMARIZER_DEADLINE_SECONDS: int = Field(default=270, ge=30, le=590)
    MEDICAL_ASSISTANT_DB: str = str(PROJECT_ROOT / "medical-assistant" / "data.sqlite3")
    MEDICAL_ASSISTANT_API_KEYS: str = ""
    MEDICAL_ASSISTANT_CORS_ORIGINS: str = "http://localhost:5174,http://127.0.0.1:5174,http://localhost:8000,http://127.0.0.1:8000"
    MAX_UPLOAD_MB: int = 15
    MAX_MESSAGE_CHARS: int = 5000
    # Agent (see MEDICAL_ASSISTANT_AGENT_IMPLEMENTATION_PLAN.md). Default true since phase 6b (the old rule chain is gone).
    # false = triage-only mode: one model call with the triage prompt, no tools (no doctors, hospital facts, records or booking). The flag is removed in a later cleanup.
    AGENT_ENABLED: bool = True
    CHAT_FALLBACK_TIMEOUT_SECONDS: int = Field(default=60, ge=10, le=300)   # longest a chat turn waits for the local model after Groq failed (a slow CPU model must not hang the chat)
    CHAT_HISTORY_MESSAGES: int = Field(default=6, ge=2, le=40)      # most earlier chat messages sent to the model with each turn (the newest is always included). Keeps the prompt, and Groq's per-minute token use, from growing with the chat
    AGENT_MAX_STEPS: int = Field(default=4, ge=1, le=8)      # most model calls in one agent run (a bad value must not remove the cap)
    AGENT_PROPOSAL_TTL_SECONDS: int = Field(default=600, ge=30, le=600)   # booking proposal expiry; 600 s confirmed, bounds 30-600 (decided), so a bad value cannot lengthen it. Used from phase 3.
    # Phase 6: meaning-based search over the patient's own records and the doctor directory. Off by default: it needs chromadb, the e5 model and an
    # index built by `python -m app.record_sync`. MIN_SCORE is a cosine cut-off; 0 keeps every hit (the database re-check still applies). Calibrate with the real model.
    RECORD_SEARCH_ENABLED: bool = False
    RECORD_SEARCH_MAX_RESULTS: int = Field(default=5, ge=1, le=10)
    RECORD_SEARCH_MIN_SCORE: float = Field(default=0.0, ge=0.0, le=1.0)
    model_config = SettingsConfigDict(env_file=(str(PROJECT_ROOT / "medical-assistant" / ".env"), str(PROJECT_ROOT / "backend" / ".env")), extra="ignore")

    @property
    def cors_origins(self) -> list[str]:
        return [item.strip() for item in self.MEDICAL_ASSISTANT_CORS_ORIGINS.split(",") if item.strip()]


settings = Settings()
