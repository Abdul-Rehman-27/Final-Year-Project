from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_FALLBACK_MODELS: str = "openai/gpt-oss-20b,qwen/qwen3.8-27b"   # comma list: tried in order when GROQ_MODEL fails (each Groq model has its own token limit)
    GROQ_SMALL_MODEL: str = "openai/gpt-oss-20b"   # short helper calls (understanding the message, condensing a long one, language check); empty = use the chat model
    GROQ_DEBUG_LOG: bool = False     # True: log the model's rejected output (first 400 chars) on a 400 json_validate_failed. It can contain patient text: for local debugging only
    OLLAMA_FALLBACK_ENABLED: bool = False     # when False, a failed Groq call never goes to the local model (it is slow on CPUs)
    GROQ_REASONING_EFFORT: str = "low"      # only sent to openai/gpt-oss-* models ("low", "medium", "high"; empty = do not send). Low cuts the hidden reasoning tokens a lot: the free tier allows only 8000 tokens per minute
    # Groq free tier: each model allows 8000 tokens per minute, and ONE request (prompt + max_completion_tokens) may not be bigger than that (413).
    # Every request is fitted under GROQ_TPM_LIMIT - GROQ_TOKEN_MARGIN (the real limit is read from Groq's response headers once known).
    GROQ_TPM_LIMIT: int = Field(default=8000, ge=1000, le=1000000)
    GROQ_TOKEN_MARGIN: int = Field(default=500, ge=0, le=4000)
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = ""
    OLLAMA_NUM_CTX: int = Field(default=8192, ge=2048, le=131072)     # context window asked from Ollama. Its own default is only a few thousand tokens, which would silently cut the agent prompt (instructions + tools + records). More = more RAM
    OLLAMA_KEEP_ALIVE: str = "30m"      # how long Ollama keeps the model in memory after a call, so the first fallback after a quiet period is not a cold load ("0" = unload at once, "-1" = never)
    OLLAMA_CONNECT_TIMEOUT_SECONDS: float = Field(default=3.0, ge=0.5, le=30.0)     # a stopped Ollama or a blocked port must fail in seconds, not use up the whole model wait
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
    MAX_MESSAGE_CHARS: int = 12000      # longer messages are accepted: a message over LONG_MESSAGE_TOKENS is condensed for the model (the original is stored as written)
    LONG_MESSAGE_TOKENS: int = Field(default=500, ge=150, le=4000)      # estimated tokens above which the patient's message is condensed once before the agent runs
    CHAT_HISTORY_MESSAGES: int = Field(default=6, ge=2, le=40)      # most earlier chat messages sent to the model with each turn (the newest is always included); older ones are also cut to 700 characters
    # Agent (see MEDICAL_ASSISTANT_AGENT_IMPLEMENTATION_PLAN.md). Default true since phase 6b (the old rule chain is gone).
    # false = triage-only mode: one model call with the triage prompt, no tools (no doctors, hospital facts, records or booking). The flag is removed in a later cleanup.
    AGENT_ENABLED: bool = True
    CHAT_FALLBACK_TIMEOUT_SECONDS: int = Field(default=60, ge=10, le=300)   # longest a chat turn waits for the local model after Groq failed (a slow CPU model must not hang the chat)
    AGENT_MAX_STEPS: int = Field(default=4, ge=1, le=8)      # most model calls in one agent run (a bad value must not remove the cap)
    AGENT_PROPOSAL_TTL_SECONDS: int = Field(default=600, ge=30, le=600)   # booking proposal expiry; 600 s confirmed, bounds 30-600 (decided), so a bad value cannot lengthen it. Used from phase 3.
    # Phase 6: meaning-based search over the patient's own records and the doctor directory. Off by default: it needs chromadb, the e5 model and an
    # index built by `python -m app.record_sync`. MIN_SCORE is a cosine cut-off; 0 keeps every hit (the database re-check still applies). Calibrate with the real model.
    RECORD_SEARCH_ENABLED: bool = False
    RECORD_SEARCH_MAX_RESULTS: int = Field(default=5, ge=1, le=10)
    RECORD_SEARCH_MIN_SCORE: float = Field(default=0.0, ge=0.0, le=1.0)
    # Phase 4: `search_medical_knowledge` over the MedlinePlus index (phase 3: `python -m app.rag.medlineplus_ingest`). Off by default: it needs chromadb,
    # the e5 model and the index. MIN_SIMILARITY is PROVISIONAL (cosines are bunched 0.85-0.93): calibrate in phase 5.
    # Second emergency layer: one SHORT model call (about 250 tokens, JSON yes / no) on a message the word list did not flag. Fails safe to "no extra signal" on any error. Tests turn it off.
    MEDICAL_EMERGENCY_MODEL_CHECK: bool = True
    # The model reads the MEANING of every patient message the word list did not flag (any Urdu / Roman Urdu spelling): it can raise an emergency and add symptoms,
    # duration and intent. One short extra model call per message; falls back to the word list on any failure. true = on (default); it replaces the yes / no check above.
    MEDICAL_MODEL_UNDERSTANDING: bool = True
    # After symptoms and duration, ask ONE more question (severity + associated symptoms that fit the main symptom) before the assessment.
    MEDICAL_FOLLOWUP_DETAILS: bool = True
    MEDICAL_KB_ENABLED: bool = False
    MEDICAL_KB_MIN_SIMILARITY: float = Field(default=0.88, ge=0.0, le=1.0)
    MEDICAL_KB_MIN_MARGIN: float = Field(default=0.0, ge=0.0, le=0.5)     # top-1 minus top-2 topic similarity needed (0 = off). PROVISIONAL: calibrate with `python -m app.rag.calibrate_kb`
    MEDICAL_KB_MAX_TOPICS: int = Field(default=2, ge=1, le=3)
    MEDICAL_KB_CHUNKS_PER_TOPIC: int = Field(default=2, ge=1, le=4)
    MEDICAL_KB_MAX_CHARS: int = Field(default=3200, ge=500, le=8000)    # evidence shown to the model per call (Groq free tier: 8000 tokens per minute)
    model_config = SettingsConfigDict(env_file=(str(PROJECT_ROOT / "medical-assistant" / ".env"), str(PROJECT_ROOT / "backend" / ".env")), extra="ignore")

    @property
    def cors_origins(self) -> list[str]:
        return [item.strip() for item in self.MEDICAL_ASSISTANT_CORS_ORIGINS.split(",") if item.strip()]


settings = Settings()
