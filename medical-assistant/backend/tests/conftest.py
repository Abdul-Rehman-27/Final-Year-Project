"""Tests never use the shared PostgreSQL, even when a .env points at it (environment variables win over .env)."""
import os

os.environ["MEDICAL_ASSISTANT_DATABASE_URL"] = ""
os.environ["SUMMARIZER_DATABASE_URL"] = ""
os.environ["MEDICAL_MODEL_UNDERSTANDING"] = "false"       # same reason: tests/test_model_understanding.py turns it on
os.environ["MEDICAL_EMERGENCY_MODEL_CHECK"] = "false"
os.environ["MEDICAL_FOLLOWUP_DETAILS"] = "false"           # older flow tests expect the card right after the duration; tests/test_followup_details.py turns it on      # existing tests count model calls; tests/test_emergency_model_check.py turns it on
