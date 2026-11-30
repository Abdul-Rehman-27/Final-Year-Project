"""Prompt-size guards: the chat history sent to the model is capped, and patient records are attached only when the message matches them."""
from test_send_message import calls, new_conversation, send  # noqa: F401  (importing it also installs the fake model and the temporary database)

from fastapi.testclient import TestClient

from app import api
from app.core import settings
from app.main import app


def agent_call(calls_made):
    return [c for c in calls_made if c["messages"][0]["content"].startswith("You are the decision layer")][0]


def chat_turns(call):
    return [m for m in call["messages"][1:] if m["role"] != "system"]


def test_history_is_capped_and_keeps_the_newest_message():
    with TestClient(app) as client:
        conversation_id = new_conversation(client)
        for number in range(8):
            send(client, conversation_id, f"question number {number}")
        calls.clear()
        send(client, conversation_id, "the newest question")
        turns = chat_turns(agent_call(calls))
        assert len(turns) <= settings.CHAT_HISTORY_MESSAGES
        assert turns[0]["role"] == "user"                       # the cut never starts on an assistant reply
        assert turns[-1] == {"role": "user", "content": "the newest question"}
        assert not any(t["content"] == "question number 0" for t in turns)


def test_short_chats_are_sent_whole():
    with TestClient(app) as client:
        conversation_id = new_conversation(client)
        send(client, conversation_id, "first")
        calls.clear()
        send(client, conversation_id, "second")
        assert [t["content"] for t in chat_turns(agent_call(calls))][0] == "first"


def test_a_message_with_no_searchable_word_attaches_no_patient_records():
    with api.db.connect() as conn:
        conn.execute("INSERT INTO patient_records(patient_id, category, content, metadata) VALUES (?, ?, ?, ?)", ("p-size", "note", "Some stored note about the patient", "{}"))
    assert api.find_patient_facts("p-size", "hi") == []         # \"hi\" has no word of 3+ letters: it used to match every record
    assert api.find_patient_facts("p-size", "ok") == []
    assert len(api.find_patient_facts("p-size", "stored note")) == 1
