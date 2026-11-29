"""Phase 3: booking proposals. The model can only PROPOSE a change; the server alone confirms it.

Rules (requirements, not options; see MEDICAL_ASSISTANT_AGENT_IMPLEMENTATION_PLAN.md, phase 3):
- A proposal is stored in `conversations.state["proposals"]` (no schema change) with id, patient, conversation, action, params,
  summary, expiry and a `used` flag. `propose_*` tools check the slot / appointment first and only then store it.
- `confirm_proposal` checks, in this order: it exists -> belongs to this patient AND this conversation -> not used / closed ->
  NOT EXPIRED -> the slot / appointment is still valid right now. Only then it sets `used` and hands the request to
  `portal_flow.issue_action(...)`, which gives the page a `portal_action` (the portal still applies every booking rule).
- An expired proposal is closed and never executed, never extended, never revived by a later "yes". The patient must ask
  again, which creates a NEW proposal and so runs a FRESH availability check.
- The clock is `connector.now()` (server). Never a time from the model or the browser.
- The model has no confirm tool. Confirmation comes from the patient only: a typed yes (`portal_flow.is_yes`) while exactly
  one proposal is open, or the fixed message `Confirm proposal <id>`. Both run through the same checks here.
- Known limit: two simultaneous requests could both read the state before either saves it. The portal then refuses the second
  one (slot taken / patient overlap), because the portal is the final authority.
"""
from __future__ import annotations

import asyncio
import re
import uuid
from datetime import date, datetime, timedelta, timezone

from app import portal_flow
from app.core import settings

KEY = "proposals"
KEEP = 10
MIN_TTL, MAX_TTL = 30, 600
CONFIRM_MESSAGE = re.compile(r"^confirm proposal ([0-9a-f]{32})$")
TIME_TEXT = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def confirm_message(proposal_id: str) -> str:
    """The fixed text a Confirm button sends back (works in every language, no model involved)."""
    return f"Confirm proposal {proposal_id}"


def _utc(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc)


def ttl_seconds(ttl: int | None = None) -> int:
    value = settings.AGENT_PROPOSAL_TTL_SECONDS if ttl is None else ttl
    return max(MIN_TTL, min(int(value), MAX_TTL))   # a bad value can shorten the window, never lengthen it past 600


def create(state: dict, *, patient_id, conversation_id: str, action: str, params: dict, summary: dict, language: str, now: datetime, ttl: int | None = None) -> dict:
    """Store a new proposal. Earlier open proposals of the same patient and conversation are closed (\"superseded\")."""
    items = state.setdefault(KEY, {})
    for old in items.values():
        if old["patient_id"] == str(patient_id) and old["conversation_id"] == conversation_id and not old["used"] and not old["closed"]:
            old["closed"] = "superseded"
    proposal_id = uuid.uuid4().hex
    items[proposal_id] = {
        "id": proposal_id, "patient_id": str(patient_id), "conversation_id": conversation_id, "action": action, "params": params, "summary": summary,
        "language": language, "created_at": _utc(now).isoformat(), "expires_at": (_utc(now) + timedelta(seconds=ttl_seconds(ttl))).isoformat(),
        "used": False, "closed": None,
    }
    while len(items) > KEEP:
        items.pop(next(iter(items)))
    return items[proposal_id]


def is_expired(proposal: dict, now: datetime) -> bool:
    return _utc(now) >= datetime.fromisoformat(proposal["expires_at"])


def latest_open(state: dict, patient_id, conversation_id: str) -> dict | None:
    """The newest proposal of this patient and conversation that is neither used nor closed (it may be past its expiry)."""
    for proposal in reversed(list((state.get(KEY) or {}).values())):
        if proposal["patient_id"] == str(patient_id) and proposal["conversation_id"] == conversation_id:
            return proposal if not proposal["used"] and not proposal["closed"] else None   # only the newest proposal can be answered with a bare yes
    return None


def valid_open(state: dict, patient_id, conversation_id: str, now: datetime) -> dict | None:
    proposal = latest_open(state, patient_id, conversation_id)
    return proposal if proposal and not is_expired(proposal, now) else None


# ---------------------------------------------------------------- wording (built from the existing tables, so Urdu / Roman Urdu stay correct)
def confirm_view(proposal: dict) -> tuple[str, dict]:
    """(text, structured card) that asks the patient to confirm. Built from the stored proposal, never from model text."""
    language, action, summary = proposal["language"], proposal["action"], proposal["summary"]
    w = portal_flow.words(language)
    if action == "book":
        lines = [w["confirm_book"], *portal_flow.detail_lines(language, summary["doctor_name"], summary.get("department", ""), summary["date"], summary["time"], summary.get("room", "")), w["confirm_tail"]]
        text = "\n".join(lines)
    elif action == "reschedule":
        text = w["confirm_move"].format(doctor=summary["doctor_name"], old=portal_flow.when_text(summary["old_date"], summary["old_time"], language), new=portal_flow.when_text(summary["date"], summary["time"], language))
    elif action == "cancel_all":     # the card lists every appointment; its Yes button sends a typed yes, which confirms this proposal
        text = w["confirm_cancel_all"].format(count=len(summary["appointments"]))
        return text, {"type": "confirm_cancel_all", "appointments": summary["appointments"], "proposal_id": proposal["id"], "confirm_message": confirm_message(proposal["id"]),
                      "expires_at": proposal["expires_at"]}
    else:
        text = w["confirm_cancel"].format(doctor=summary["doctor_name"], when=portal_flow.when_text(summary["date"], summary["time"], language))
    card = {"type": "confirm", "action": action, "appointment": dict(summary), "proposal_id": proposal["id"], "confirm_message": confirm_message(proposal["id"]),
            "expires_at": proposal["expires_at"]}
    return text, card


def status_text(status: str, language: str) -> str:
    return portal_flow.words(language)[f"proposal_{status}"]


# ---------------------------------------------------------------- the checks
async def _still_valid(proposal: dict, patient: int, connector) -> bool:
    """Right before acting: is the slot (book / move) or the appointment (move / cancel) still free / still the patient's?"""
    params, action = proposal["params"], proposal["action"]
    if action == "book":
        day = date.fromisoformat(params["date"])
        slots = await asyncio.to_thread(connector.slots, params["doctor_id"], day, patient)
        return any(slot["time"] == params["time"] for slot in slots)
    mine = {a["id"]: a for a in await asyncio.to_thread(connector.appointments, patient)}
    if action == "cancel_all":
        return any(i in mine for i in params["appointment_ids"])     # the portal still checks each one; the outcome reports any that fail
    current = mine.get(params["appointment_id"])
    if current is None:
        return False
    if action == "cancel":
        return True
    day = date.fromisoformat(params["date"])
    slots = await asyncio.to_thread(connector.slots, current["doctor_id"], day, patient, current["id"])
    return any(slot["time"] == params["time"] for slot in slots)


async def _options_card(proposal: dict, patient: int, connector) -> dict | None:
    """After a change of mind by the world: show the patient the doctor's current free times. Best effort."""
    try:
        params = proposal["params"]
        if proposal["action"] == "book":
            doctor = next((d for d in await asyncio.to_thread(connector.doctors) if d["id"] == params["doctor_id"]), None)
            ignore = None
        else:
            current = next((a for a in await asyncio.to_thread(connector.appointments, patient) if a["id"] == params["appointment_id"]), None)
            if current is None or proposal["action"] == "cancel":
                return None
            doctor, ignore = {"id": current["doctor_id"], "name": current["doctor_name"], "department": "", "specialty": ""}, current["id"]
        if not doctor:
            return None
        card = await portal_flow.card_for(connector, doctor, patient, None, ignore)
        return {"type": "doctors", "doctors": [card], "booking_enabled": True}
    except Exception:
        return None


async def confirm_proposal(state: dict, proposal_id: str, *, patient_id, conversation_id: str, connector) -> dict:
    """Result dict: {"status": "issued"|"not_found"|"already_used"|"expired"|"changed", "language": str, "answer": str, "structured": dict|None}."""
    proposal = (state.get(KEY) or {}).get(proposal_id)
    if proposal is None or proposal["patient_id"] != str(patient_id) or proposal["conversation_id"] != conversation_id:
        return {"status": "not_found", "language": "english", "answer": status_text("unknown", "english"), "structured": None}
    language = proposal["language"]
    if proposal["used"] or proposal["closed"]:
        return {"status": "already_used", "language": language, "answer": status_text("used", language), "structured": None}
    if is_expired(proposal, connector.now()):
        proposal["closed"] = "expired"
        return {"status": "expired", "language": language, "answer": status_text("expired", language), "structured": None}
    patient = int(patient_id)
    if not await _still_valid(proposal, patient, connector):
        proposal["closed"] = "changed"
        card = await _options_card(proposal, patient, connector)
        return {"status": "changed", "language": language, "answer": status_text("changed", language), "structured": card}
    proposal["used"] = True          # BEFORE the request is issued: a repeated yes can never act twice
    answer, structured = portal_flow.issue_action(state, proposal["action"], proposal["params"], language, proposal["summary"])
    return {"status": "issued", "language": language, "answer": answer, "structured": structured}


async def direct_reply(state: dict, user_text: str, *, patient_id, conversation_id: str, connector) -> tuple[str, dict | None, str] | None:
    """(answer, structured, language) when the message is the patient's answer to an open proposal, else None (the model handles it).
    No model call happens here: yes / no and the fixed confirm message are decided by the server."""
    text = portal_flow.norm(user_text)
    fixed = CONFIRM_MESSAGE.match(text)
    if fixed:
        result = await confirm_proposal(state, fixed.group(1), patient_id=patient_id, conversation_id=conversation_id, connector=connector)
        return result["answer"], result["structured"], result["language"]
    proposal = latest_open(state, patient_id, conversation_id)
    if proposal is None:
        return None
    if portal_flow.is_yes(text):
        result = await confirm_proposal(state, proposal["id"], patient_id=patient_id, conversation_id=conversation_id, connector=connector)
        return result["answer"], result["structured"], result["language"]
    if portal_flow.is_no(text):
        proposal["closed"] = "declined"
        return portal_flow.words(proposal["language"])["declined"], None, proposal["language"]
    return None


def open_note(state: dict, patient_id, conversation_id: str, now: datetime) -> str | None:
    """A short system note for the model: a proposal is waiting for the patient's answer. It has no ids and no confirm tool."""
    proposal = valid_open(state, patient_id, conversation_id, now)
    if proposal is None:
        return None
    summary = proposal["summary"]
    if proposal["action"] == "cancel_all":
        return (f"A proposal is waiting for the patient's yes or no: cancel all {len(summary['appointments'])} of the patient's appointments. Only the patient's own reply of yes confirms it "
                "(the server handles that). Do not say it is done. If the patient wants something different, use the propose tools again.")
    what = {"book": "book", "reschedule": "move an appointment to", "cancel": "cancel the appointment with"}[proposal["action"]]
    return (f"A proposal is waiting for the patient's yes or no: {what} {summary.get('doctor_name', '')} on {summary.get('date', '')} at {summary.get('time', '')}. "
            "Only the patient's own reply of yes confirms it (the server handles that). Do not say it is done. If the patient wants something different, use the propose tools again.")
