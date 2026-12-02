"""Phase 0: the agent settings exist, default to the safe values, and the flag does nothing yet."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MEDICAL_ASSISTANT_DB", str(Path(tempfile.mkdtemp()) / "test.sqlite3"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import api
from app.core import Settings
from app.main import app


def fresh(**env):
    """Settings built from defaults plus the given values, ignoring any .env file on the machine."""
    return Settings(_env_file=None, **env)


def test_defaults_are_the_safe_ones(monkeypatch):
    for name in ("AGENT_ENABLED", "AGENT_MAX_STEPS", "AGENT_PROPOSAL_TTL_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    settings = fresh()
    assert settings.AGENT_ENABLED is True             # phase 6b: the agent is the chat; false = triage-only mode
    assert settings.AGENT_MAX_STEPS == 4
    assert settings.AGENT_PROPOSAL_TTL_SECONDS == 600  # confirmed in the plan


def test_flag_and_limits_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("AGENT_ENABLED", "true")
    monkeypatch.setenv("AGENT_MAX_STEPS", "3")
    monkeypatch.setenv("AGENT_PROPOSAL_TTL_SECONDS", "300")
    settings = fresh()
    assert (settings.AGENT_ENABLED, settings.AGENT_MAX_STEPS, settings.AGENT_PROPOSAL_TTL_SECONDS) == (True, 3, 300)


@pytest.mark.parametrize("value", ["0", "-1", "9", "100"])
def test_a_bad_step_limit_is_refused_so_the_cap_cannot_be_removed(monkeypatch, value):
    monkeypatch.setenv("AGENT_MAX_STEPS", value)
    with pytest.raises(ValidationError):
        fresh()


@pytest.mark.parametrize("enabled", [False, True])
def test_the_flag_switches_between_triage_only_and_the_agent(monkeypatch, enabled):
    """Phase 6b: false = triage only (the triage prompt, no tools); true runs the agent protocol (its prompt starts with the decision-layer text)."""
    calls = []

    async def fake_chat(messages, max_tokens=700, json_mode=False, **_options):
        calls.append(messages)
        text = '{"action": "final", "reply": {"type": "message", "message": "MODEL ANSWER"}}' if enabled else '{"type": "message", "message": "MODEL ANSWER"}'
        return {"text": text, "usage": {}, "provider": "fake", "model": "fake"}

    monkeypatch.setattr(api, "chat", fake_chat)
    monkeypatch.setattr(api.settings, "AGENT_ENABLED", enabled)
    with TestClient(app) as client:   # the `with` runs the app start-up that creates the tables
        conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "p-agent-flag"}).json()["id"]
        reply = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "p-agent-flag", "message": "I have a mild headache since yesterday"})
    assert reply.status_code == 200 and reply.json()["answer"] == "MODEL ANSWER"
    used_agent = any(messages[0]["content"].startswith("You are the decision layer") for messages in calls)
    used_old = any(messages[0]["content"] == api.REPLY_SYSTEM_PROMPT for messages in calls)
    assert (used_agent, used_old) == (enabled, not enabled)


@pytest.mark.parametrize("value", ["0", "29", "601", "-5"])
def test_proposal_ttl_outside_30_to_600_is_rejected(monkeypatch, value):
    monkeypatch.setenv("AGENT_PROPOSAL_TTL_SECONDS", value)
    with pytest.raises(ValidationError):
        fresh()


@pytest.mark.parametrize("value", ["30", "600"])
def test_proposal_ttl_edges_are_accepted(monkeypatch, value):
    monkeypatch.setenv("AGENT_PROPOSAL_TTL_SECONDS", value)
    assert fresh().AGENT_PROPOSAL_TTL_SECONDS == int(value)
