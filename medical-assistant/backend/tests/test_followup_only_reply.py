import os
import sys
import tempfile
from pathlib import Path

os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import api

FOLLOW_UP_ONLY = '{"type":"medical","message":"","symptoms":[],"condition":"","possible_causes":[],"quick_tips":[],"emergency":{"level":"not_emergency","reason":"no immediate danger"},"follow_up_question":"Which **other symptoms** are you experiencing?"}'


def test_follow_up_only_reply_becomes_message():
    assert api.parse_structured_reply(FOLLOW_UP_ONLY) == {"type": "message", "message": "Which **other symptoms** are you experiencing?"}


def test_empty_medical_reply_is_still_rejected():
    assert api.parse_structured_reply('{"type":"medical","symptoms":[],"condition":"","possible_causes":[],"quick_tips":[],"follow_up_question":""}') is None


def test_fallback_never_returns_raw_json():
    assert api.safe_fallback_text(FOLLOW_UP_ONLY) == "Which other symptoms are you experiencing?"
    assert api.safe_fallback_text('{"broken json') == api.NO_REPLY_MESSAGE
    assert api.safe_fallback_text("Plain text answer") == "Plain text answer"
