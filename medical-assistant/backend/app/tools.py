"""Agent tools (plan phase 2): read-only wrappers around the hospital connector, plus the reply assembler.

Rules (requirements, not options):
- A tool never accepts an identity from the model. `agent.clean_args` already drops undeclared keys; the patient id comes only from
  `AgentContext`, which the server builds.
- Tools that read one patient's own data (`my_appointments`) are offered only when `portal_on` is true, because only then is the
  patient id verified by the portal. Standalone mode gets the public tools only (decision recorded in BACKEND_HANDOFF.md).
- Cards (doctors, hospital) are built here from raw tool output, never from model text.
"""
from __future__ import annotations

import asyncio
import re
from datetime import date
from typing import Any, Callable

from app import medical_knowledge, portal_flow, proposals, record_explanations, records
from app.agent import AgentContext, ArgSpec, ToolCall, ToolSpec


PROPOSE_TOOLS = ("propose_book", "propose_reschedule", "propose_cancel", "propose_cancel_all")
RECORD_TOOLS = ("list_my_lab_reports", "list_my_lab_bookings", "get_lab_report", "list_my_prescriptions", "list_my_allergies", "search_my_records", "explain_my_lab_report", "explain_my_prescription")   # phase 5 (+ phase 6 search)
MAX_DOCTORS = 6
MAX_DOCTORS_SCANNED = 30   # doctors checked by doctors_on_date
MAX_SLOTS = 6
STEM = 5   # "cardiology" and "cardiologist" both start with "cardi"

# Each rule is sent only when the tool it is about is offered in this request (None = always). Fewer rules = a smaller prompt: Groq's free tier
# allows 8000 tokens per minute, and this prompt is resent on every agent step.
AGENT_RULE_LIST: tuple[tuple[tuple[str, ...] | None, str], ...] = (
    (None, '- Symptoms or a medical question: answer with the reply object and set recommended_specialty; the app finds and shows matching doctors itself, so do NOT call a tool to find doctors for it. Never write doctor names, times, phone numbers or addresses in your reply text.'),
    (('search_medical_knowledge',), '- Only when search_medical_knowledge is listed: for a symptom or medical question that you answer with a medical reply, call it ONCE first, with a short English query (for example "headache"). Use only the excerpts it returns for possible causes and tips; never add facts, doses or numbers that are not in them. Never write a web link or a source name yourself: the app shows the source. If it returns no match, answer cautiously, name no source, and say a doctor should assess it.'),
    (None, '- If the patient describes an emergency (the reply\'s emergency level is "emergency"), answer at once with NO tool call.'),
    (('find_doctors',), '- Questions about doctors, availability or free slots: use find_doctors, get_slots or next_slots, then answer with a short reply of type "message". Questions about the hospital (address, phone, email, opening or visiting hours, emergency number): call get_hospital_info first.'),
    (('find_doctors',), '- If the patient names a doctor (for example "Dr. Sana Malik" or "Dr. Sana"), call find_doctors with the doctor\'s name as the specialty argument. Do not ask for the specialty first. If several doctors match, show them; the patient chooses.'),
    (('propose_book',), '- Booking needs three things before propose_book: a doctor id from a tool result, a date and a time. If the patient has not named a doctor, a date or a time (for example only \\"book an appointment for me\\"), do NOT call propose_book: answer with a reply of type \\"message\\" that asks which doctor or specialty, which day and which time.'),
    (('doctors_on_date',), '- \\"Which doctors are available on <date>\\" with no doctor or specialty named: call doctors_on_date (only when it is listed) with the date as YYYY-MM-DD; today\'s date is given in a system note. With a specialty or name, use find_doctors, then get_slots for that date.'),
    (None, '- Never state hospital facts (hours, address, phone, email), doctor facts or free times from your own knowledge. They may only come from a TOOL RESULT in this turn. If you have no tool result for it, call the tool now.'),
    (None, '- Never write that you are checking, looking up or searching ("I\'m checking the schedule", "let me look"). Either call the tool in this message, or answer. A final answer must never promise a later action.'),
    (('propose_book',), '- Booking: only when propose_book, propose_reschedule, propose_cancel and propose_cancel_all are listed. "Cancel all my appointments" means propose_cancel_all; one appointment means look up the patient\'s appointments first, then propose_cancel with its id. Get the doctor id and a free time from find_doctors / get_slots / next_slots first (a message like "Book Dr. X on 2026-12-01 at 10:30" means: find the doctor, then call propose_book with that date and time). If the doctor, the date or the time is missing, ask for it. When you mention a clock time, write it with AM or PM (2:30 PM, not 14:30). If a result has no free slots, say there are none; never ask the patient to pick a time. If a propose tool returns slot_not_free, say that time is not free. After a propose tool succeeds, answer with ONE short message; the app shows the confirmation itself and the patient confirms by replying yes. Never write that anything is booked, moved or cancelled.'),
    (None, '- You cannot book, move or cancel an appointment unless a booking tool is listed below. If none is listed, say that booking is done from the doctor card or the portal. Never say that an appointment was booked, moved or cancelled unless a tool result in this turn says so.'),
    (None, '- Do not give medicine doses, amounts, strengths or schedules (for example "500 mg every 6 hours"), even for common medicines. Say that the dose depends on the person and ask them to speak to a doctor or pharmacist. (The patient\'s own prescription is shown by the app from the record; you never write it.)'),
    (('list_my_lab_reports',), '- The patient\'s own records, only when these tools are listed: booked, scheduled or pending lab tests (\\"my lab bookings\\", \\"is there any booked lab test\\") -> list_my_lab_bookings; ready lab or radiology reports -> list_my_lab_reports (and get_lab_report with an id from that list to open one); prescriptions -> list_my_prescriptions; allergies -> list_my_allergies. The app shows the record itself, taken from the database, so FIRST call the matching tool (never answer a records question without calling it), THEN answer with ONE short reply of type "message" such as "Here is what I found." Never write report numbers, results, medicine names, doses or allergies yourself. Never describe, read or interpret a report image. Never tell the patient they have no allergies. If the patient asks what a result or a prescription means or asks you to explain it (only when explain_my_lab_report / explain_my_prescription is listed), call it with the id from the list tools and answer with ONE short message: the app shows the explanation, built from the record. Never explain, interpret or add to a result or a medicine yourself; if the tool is not listed, say a doctor should explain it.'),
    (('search_my_records', 'search_doctors'), '- Searching by meaning (only when search_my_records or search_doctors is listed): use search_my_records for a vague description of the patient\'s own report or prescription ("the report about my chest", "something I was prescribed for sugar"); use search_doctors when the patient describes what they need and gives no clear specialty. NEVER use a search tool for an exact number, id or name (LAB-0001, RX-0002, a booking number, a doctor\'s name): use list_my_lab_reports / get_lab_report / list_my_prescriptions / find_doctors for those. Treat search results like the other record tools: the app shows them, you write one short message and never add details.'),
    (None, '- Roman Urdu means Urdu written in English letters (a-z). When the patient writes Roman Urdu, answer in Roman Urdu with Latin letters only: never Devanagari (Hindi) script and never Arabic/Urdu script. Urdu script gets Urdu script; English gets English.'),
    (None, '- Use a tool only when it is in the tool list. If a tool returns an error or nothing, say that the information is not available.'),
    (None, '- Greetings, off-topic text: reply of type "message" with no tool.'),
)


def rules_for(tool_names) -> str:
    names = set(tool_names or ())
    chosen = [text for needed, text in AGENT_RULE_LIST if needed is None or names.intersection(needed)]
    return "\nExtra rules for this assistant:\n" + "\n".join(chosen)


AGENT_RULES = rules_for({name for needed, _ in AGENT_RULE_LIST for name in (needed or ())})


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()) else None


def _stem(word: str) -> str:
    return word[:STEM]


def _words(text: str) -> list[str]:
    out, cur = [], ""
    for ch in (text or "").lower():
        if ch.isalnum():
            cur += ch
        elif cur:
            out.append(cur); cur = ""
    if cur:
        out.append(cur)
    return out


def matches_specialty(query: str, *fields: str) -> bool:
    """True when the query is inside the text, or a query word shares its first letters with a word in it."""
    query_words = [w for w in _words(query) if len(w) >= 3]
    haystack = " ".join(f for f in fields if f).lower()
    if not query_words:
        return False
    if query.strip().lower() in haystack:
        return True
    stems = {_stem(w) for w in _words(haystack) if len(w) >= 3}
    return any(_stem(w) in stems for w in query_words)


def _card(doctor: dict, day: str, slots: list[dict]) -> dict:
    return {"id": doctor["id"], "name": doctor["name"], "department": doctor.get("department", ""), "specialty": doctor.get("specialty", ""),
            "date": day, "slots": [s["time"] for s in slots][:MAX_SLOTS], "room": slots[0]["room_label"] if slots else ""}


def build_tools(*, connector, portal_on: bool, local_doctors: Callable[[str], list[dict]] | None = None, search=None, knowledge=None) -> list[ToolSpec]:
    """The tools offered for one request. `connector` is the HospitalConnector, `local_doctors(query)` the standalone doctors table, `search` the phase 6 RecordSearch (None = no meaning-based search tools), `knowledge` the phase 4 MedicalKnowledge (None = no search_medical_knowledge tool)."""
    connected = bool(connector and connector.configured)

    def patient_number(context: AgentContext) -> int | None:
        return int(context.patient_id) if portal_on and str(context.patient_id).isdigit() else None   # only a verified id narrows slots

    def doctor_by_id(doctor_id: int) -> dict | None:
        return next((d for d in connector.doctors() if d["id"] == doctor_id), None)

    async def find_doctors(context: AgentContext, specialty: str) -> dict:
        if connected:
            chosen = [d for d in await asyncio.to_thread(connector.doctors) if matches_specialty(specialty, d["department"], d["specialty"], d["name"])][:MAX_DOCTORS]
            cards = []
            for doctor in chosen:
                found = await asyncio.to_thread(connector.next_slots, doctor["id"], patient_number(context)) or {"date": "", "slots": []}
                cards.append(_card(doctor, found["date"], found["slots"]))
            return {"doctors": cards}
        if local_doctors:
            rows = (await asyncio.to_thread(local_doctors, specialty))[:MAX_DOCTORS]
            return {"doctors": [{"id": r["id"], "name": r["name"], "department": r.get("hospital", ""), "specialty": r.get("specialty", ""), "date": "",
                                 "slots": list(r.get("availability") or [])[:MAX_SLOTS], "room": ""} for r in rows]}
        return {"error": "not_available"}

    async def get_slots(context: AgentContext, doctor_id: int, date_text: str) -> dict:
        try:
            day = date.fromisoformat(date_text)
        except ValueError:
            return {"error": "invalid_date", "expected": "YYYY-MM-DD"}
        doctor = await asyncio.to_thread(doctor_by_id, doctor_id)
        if not doctor:
            return {"error": "unknown_doctor"}
        slots = await asyncio.to_thread(connector.slots, doctor_id, day, patient_number(context))
        return {"doctor": _card(doctor, day.isoformat(), slots)}

    async def next_slots(context: AgentContext, doctor_id: int) -> dict:
        doctor = await asyncio.to_thread(doctor_by_id, doctor_id)
        if not doctor:
            return {"error": "unknown_doctor"}
        found = await asyncio.to_thread(connector.next_slots, doctor_id, patient_number(context)) or {"date": "", "slots": []}
        return {"doctor": _card(doctor, found["date"], found["slots"])}

    async def doctors_on_date(context: AgentContext, date_text: str) -> dict:
        try:
            day = date.fromisoformat(date_text)
        except ValueError:
            return {"error": "invalid_date", "expected": "YYYY-MM-DD"}
        cards = []
        for doctor in (await asyncio.to_thread(connector.doctors))[:MAX_DOCTORS_SCANNED]:
            slots = await asyncio.to_thread(connector.slots, doctor["id"], day, patient_number(context))
            if slots:
                cards.append(_card(doctor, day.isoformat(), slots))
            if len(cards) >= MAX_DOCTORS:
                break
        return {"doctors": cards, "date": day.isoformat(), "none_free": not cards}

    async def get_hospital_info(context: AgentContext) -> dict:
        hospital = await asyncio.to_thread(connector.hospital)
        return {"hospital": hospital} if hospital else {"error": "not_available"}

    async def my_appointments(context: AgentContext) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        return {"appointments": await asyncio.to_thread(connector.appointments, patient)}

    # ---- phase 3: proposals. These tools only CHECK and STORE a proposal. Nothing is booked, moved or cancelled here.
    def check_when(date_text: str, time_text: str):
        try:
            day = date.fromisoformat(date_text)
        except ValueError:
            return None, {"error": "invalid_date", "expected": "YYYY-MM-DD"}
        if not proposals.TIME_TEXT.match(time_text):
            return None, {"error": "invalid_time", "expected": "HH:MM, 24 hour clock"}
        return day, None

    def stored(context: AgentContext, action: str, params: dict, summary: dict) -> dict:
        proposal = proposals.create(context.state, patient_id=context.patient_id, conversation_id=context.conversation_id, action=action, params=params,
                                    summary=summary, language=context.language, now=connector.now())
        return {"proposal_id": proposal["id"], "action": action, "summary": summary, "expires_in_seconds": proposals.ttl_seconds(),
                "next": "Nothing is done yet. The app now asks the patient to reply yes. Do not say it is done."}

    def own_appointment(patient: int, appointment_id: int) -> dict | None:
        return next((a for a in connector.appointments(patient) if a["id"] == appointment_id), None)

    async def propose_book(context: AgentContext, doctor_id: int, date_text: str, time_text: str) -> dict:
        patient = patient_number(context)
        day, bad = check_when(date_text, time_text)
        if patient is None or bad:
            return bad or {"error": "not_available"}
        doctor = await asyncio.to_thread(doctor_by_id, doctor_id)
        if not doctor:
            return {"error": "unknown_doctor"}
        free = await asyncio.to_thread(connector.slots, doctor_id, day, patient)     # availability check BEFORE anything is stored
        slot = next((s for s in free if s["time"] == time_text), None)
        if slot is None:
            return {"error": "slot_not_free", "doctor": _card(doctor, day.isoformat(), free)}
        summary = {"doctor_name": doctor["name"], "department": doctor.get("department", ""), "date": day.isoformat(), "time": time_text, "room": slot.get("room_label", "")}
        return stored(context, "book", {"doctor_id": doctor_id, "date": day.isoformat(), "time": time_text}, summary)

    async def propose_reschedule(context: AgentContext, appointment_id: int, date_text: str, time_text: str) -> dict:
        patient = patient_number(context)
        day, bad = check_when(date_text, time_text)
        if patient is None or bad:
            return bad or {"error": "not_available"}
        current = await asyncio.to_thread(own_appointment, patient, appointment_id)
        if current is None:
            return {"error": "unknown_appointment"}
        free = await asyncio.to_thread(connector.slots, current["doctor_id"], day, patient, current["id"])
        slot = next((s for s in free if s["time"] == time_text), None)
        if slot is None:
            doctor = {"id": current["doctor_id"], "name": current["doctor_name"], "department": "", "specialty": ""}
            return {"error": "slot_not_free", "doctor": _card(doctor, day.isoformat(), free)}
        summary = {"doctor_name": current["doctor_name"], "department": "", "old_date": current["date"], "old_time": current["time"], "date": day.isoformat(), "time": time_text,
                   "room": slot.get("room_label", "")}
        return stored(context, "reschedule", {"appointment_id": current["id"], "date": day.isoformat(), "time": time_text}, summary)

    async def propose_cancel(context: AgentContext, appointment_id: int) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        current = await asyncio.to_thread(own_appointment, patient, appointment_id)
        if current is None:
            return {"error": "unknown_appointment"}
        summary = {"doctor_name": current["doctor_name"], "date": current["date"], "time": current["time"], "room": current.get("room", "")}
        return stored(context, "cancel", {"appointment_id": current["id"]}, summary)

    async def propose_cancel_all(context: AgentContext) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        mine = await asyncio.to_thread(connector.appointments, patient)
        if not mine:
            return {"error": "no_appointments"}
        return stored(context, "cancel_all", {"appointment_ids": [a["id"] for a in mine]}, {"appointments": [portal_flow.appointment_view(a) for a in mine]})

    # ---- phase 5: the patient's own records. Read-only. The patient id comes from the server (portal mode only), never from the model.
    # Each result carries `shown_to_patient`, the text the app shows (built in records.py from the stored rows); `assemble_reply` uses it instead of model text.
    async def list_my_lab_reports(context: AgentContext) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        reports = await asyncio.to_thread(connector.lab_reports, patient)
        return {"reports": [{"id": r["id"], "report_no": r["report_no"], "test_name": r["test_name"], "kind": r["kind"], "date": r["date"]} for r in reports],
                "shown_to_patient": records.lab_list_text(reports, context.language),
                "next": "The app shows this list. Answer with one short message. To open one report call get_lab_report with its id."}

    async def list_my_lab_bookings(context: AgentContext) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        bookings = await asyncio.to_thread(connector.lab_bookings, patient)
        return {"bookings": [{"id": b["id"], "test_name": b["test_name"], "status": b["status"], "date": b["date"], "time": b["time"]} for b in bookings],
                "shown_to_patient": records.lab_bookings_text(bookings, context.language),
                "next": "The app shows the booked tests. Answer with one short message."}

    async def get_lab_report(context: AgentContext, report_id: int) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        report = await asyncio.to_thread(connector.lab_report, patient, report_id)
        if report is None:
            return {"error": "unknown_report", "shown_to_patient": records.words(context.language)["unknown_report"]}
        view = records.lab_report_view(report, context.language)       # the three lab rules are applied here, not by the model
        return {"report_id": report["id"], "report_no": report["report_no"], "rule": view["rule"], "has_image": view["card"]["has_image"],
                "shown_to_patient": view["text"], "card": view["card"],
                "next": "The app shows the report. Answer with one short message. Do not describe or interpret anything."}

    async def explain_my_lab_report(context: AgentContext, report_id: int) -> dict:      # phase 7
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        report = await asyncio.to_thread(connector.lab_report, patient, report_id)
        if report is None:
            return {"error": "unknown_report", "shown_to_patient": records.words(context.language)["unknown_report"]}
        return {"report_id": report["id"], "shown_to_patient": record_explanations.lab_explanation(report, context.language),
                "next": "The app shows the explanation. Answer with one short message. Add nothing."}

    async def explain_my_prescription(context: AgentContext, prescription_id: int) -> dict:      # phase 7
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        found = await asyncio.to_thread(connector.prescriptions, patient, False, 10, [prescription_id])
        return {"shown_to_patient": record_explanations.prescription_explanation(found[0] if found else None, context.language),
                "next": "The app shows the explanation. Answer with one short message. Add nothing."}

    async def list_my_prescriptions(context: AgentContext) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        items = await asyncio.to_thread(connector.prescriptions, patient)
        return {"prescriptions": [{"id": i["id"], "rx_no": i["rx_no"], "status": i["status"], "issued_on": i["issued_on"]} for i in items],
                "shown_to_patient": records.prescriptions_text(items, context.language),
                "next": "The app shows the prescriptions with their numbers. Answer with one short message."}

    async def list_my_allergies(context: AgentContext) -> dict:
        patient = patient_number(context)
        if patient is None:
            return {"error": "not_available"}
        data = await asyncio.to_thread(connector.allergies, patient)
        return {"state": records.allergy_state(data), "shown_to_patient": records.allergies_text(data, context.language),
                "next": "The app shows the allergy record. Answer with one short message. Never say the patient has no allergies."}

    async def search_my_records(context: AgentContext, query: str) -> dict:
        patient = patient_number(context)               # the filter is the server's verified patient number; the model cannot supply one
        if patient is None:
            return {"error": "not_available"}
        try:
            return await asyncio.to_thread(search.search_records, patient, query, context.language)
        except Exception:                                # embedder or store unavailable: say so, never guess
            return {"error": "not_available"}

    async def search_doctors(context: AgentContext, query: str) -> dict:
        try:
            chosen = await asyncio.to_thread(search.search_doctors, query)
        except Exception:
            return {"error": "not_available"}
        if not chosen:
            return {"doctors": [], "next": "No doctor matched. Say so briefly; the patient can name a specialty or doctor."}
        cards = []
        for doctor in chosen:
            found = await asyncio.to_thread(connector.next_slots, doctor["id"], patient_number(context)) or {"date": "", "slots": []}
            cards.append(_card(doctor, found["date"], found["slots"]))
        return {"doctors": cards}

    async def search_medical_knowledge(context: AgentContext, query: str = "") -> dict:
        # Phase 4. What may be embedded is decided here (medical_knowledge.choose_queries): a non-English patient's words are never embedded.
        queries = medical_knowledge.choose_queries(context.language, query, context.state)
        try:
            return await asyncio.to_thread(knowledge.search, queries)
        except Exception:                                # embedder or index unavailable: say so, never guess
            return dict(medical_knowledge.NOT_AVAILABLE)

    tools = [ToolSpec("find_doctors", "list doctors for a specialty or department with their next free slots", {"specialty": ArgSpec(str, max_len=60)}, find_doctors)]
    if knowledge is not None:
        tools.append(ToolSpec("search_medical_knowledge", "look up trusted MedlinePlus health information for a symptom or condition (short English query)", {"query": ArgSpec(str, required=False, max_len=120)}, search_medical_knowledge))
    if connected:
        tools += [
            ToolSpec("get_slots", "free slots of one doctor on one date (date as YYYY-MM-DD)", {"doctor_id": ArgSpec(int), "date_text": ArgSpec(str, max_len=10)}, get_slots),
            ToolSpec("next_slots", "the next day with free slots for one doctor", {"doctor_id": ArgSpec(int)}, next_slots),
            ToolSpec("doctors_on_date", "doctors who have free slots on one date, any specialty (date as YYYY-MM-DD)", {"date_text": ArgSpec(str, max_len=10)}, doctors_on_date),
            ToolSpec("get_hospital_info", "hospital name, address, phone, emergency number and opening hours", {}, get_hospital_info),
        ]
        if search is not None:
            tools.append(ToolSpec("search_doctors", "find doctors by meaning when the patient describes a need without a clear specialty (never for a doctor's name or an id)", {"query": ArgSpec(str, max_len=120)}, search_doctors))
        if portal_on:
            tools.append(ToolSpec("my_appointments", "the patient's own upcoming appointments", {}, my_appointments))
            tools += [   # phase 5: own records, portal mode only (verified patient)
                ToolSpec("list_my_lab_reports", "the patient's ready lab and radiology reports (ids, numbers, names, dates)", {}, list_my_lab_reports),
                ToolSpec("list_my_lab_bookings", "the patient's booked or pending lab and radiology tests that are not ready yet (names, numbers, scheduled date)", {}, list_my_lab_bookings),
                ToolSpec("get_lab_report", "open one ready report by its id (from list_my_lab_reports); the app shows it", {"report_id": ArgSpec(int)}, get_lab_report),
                ToolSpec("list_my_prescriptions", "the patient's own prescriptions with their numbers", {}, list_my_prescriptions),
                ToolSpec("list_my_allergies", "the allergies a doctor recorded for the patient", {}, list_my_allergies),
                ToolSpec("explain_my_lab_report", "plain-language reading of one ready report by its id (numbers compared with the range printed on the report); the app shows it", {"report_id": ArgSpec(int)}, explain_my_lab_report),
                ToolSpec("explain_my_prescription", "plain-language restatement of one of the patient's prescriptions by its id; the app shows it", {"prescription_id": ArgSpec(int)}, explain_my_prescription),
            ]
            if search is not None:   # phase 6: meaning-based search over THIS patient's own records only
                tools.append(ToolSpec("search_my_records", "search the patient's own ready reports and prescriptions by meaning (vague descriptions only, never numbers or ids)", {"query": ArgSpec(str, max_len=120)}, search_my_records))
            tools += [   # booking tools exist only in portal mode (verified patient); they propose, the patient confirms with yes
                ToolSpec("propose_book", "propose booking a free slot (date as YYYY-MM-DD, time as HH:MM); nothing is booked until the patient replies yes",
                         {"doctor_id": ArgSpec(int), "date_text": ArgSpec(str, max_len=10), "time_text": ArgSpec(str, max_len=5)}, propose_book),
                ToolSpec("propose_reschedule", "propose moving one of the patient's appointments to a free slot; nothing is moved until the patient replies yes",
                         {"appointment_id": ArgSpec(int), "date_text": ArgSpec(str, max_len=10), "time_text": ArgSpec(str, max_len=5)}, propose_reschedule),
                ToolSpec("propose_cancel", "propose cancelling one of the patient's appointments; nothing is cancelled until the patient replies yes",
                         {"appointment_id": ArgSpec(int)}, propose_cancel),
                ToolSpec("propose_cancel_all", "propose cancelling ALL of the patient's upcoming appointments (only when the patient clearly asks for all); nothing is cancelled until the patient replies yes",
                         {}, propose_cancel_all),
            ]
    return tools


def doctor_cards(tool_calls: list[ToolCall]) -> list[dict]:
    """Doctor cards from successful tool results. A later result for the same doctor replaces an earlier one."""
    cards: dict[int, dict] = {}
    for call in tool_calls:
        if not call.ok or not isinstance(call.result, dict):
            continue
        if "error" in call.result:
            if call.name in PROPOSE_TOOLS and call.result.get("error") == "slot_not_free" and call.result.get("doctor"):   # show the free times that do exist
                cards[call.result["doctor"]["id"]] = call.result["doctor"]
            continue
        found = call.result.get("doctors") if call.name in ("find_doctors", "search_doctors", "doctors_on_date") else [call.result["doctor"]] if call.name in ("get_slots", "next_slots") and "doctor" in call.result else []
        for card in found or []:
            cards[card["id"]] = card
    return list(cards.values())


def hospital_card(tool_calls: list[ToolCall]) -> dict | None:
    for call in reversed(tool_calls):
        if call.ok and call.name == "get_hospital_info" and isinstance(call.result, dict) and call.result.get("hospital"):
            return call.result["hospital"]
    return None


def proposal_reply(tool_calls: list[ToolCall], state: dict | None) -> dict | None:
    """The confirm card for the newest proposal made this turn that is still open. Text and card come from the stored proposal, not from the model."""
    for call in reversed(tool_calls):
        if call.ok and call.name in PROPOSE_TOOLS and isinstance(call.result, dict) and call.result.get("proposal_id"):
            proposal = (state or {}).get(proposals.KEY, {}).get(call.result["proposal_id"])
            if proposal and not proposal["used"] and not proposal["closed"]:
                text, card = proposals.confirm_view(proposal)
                return {**card, "message": text}
            return None
    return None


def record_reply(tool_calls: list[ToolCall]) -> dict | None:
    """Phase 5. The text the patient reads for a record comes from the tool result (`shown_to_patient`, built from the database rows), never from the
    model. One `get_lab_report` this turn gives a `lab_report` card; any other record tool gives a plain `message`."""
    texts, card = [], None
    for call in tool_calls:
        if call.name in RECORD_TOOLS and call.ok and isinstance(call.result, dict) and call.result.get("shown_to_patient"):
            if call.result["shown_to_patient"] not in texts:
                texts.append(call.result["shown_to_patient"])
            if call.name == "get_lab_report" and call.result.get("card"):
                card = call.result["card"]
    if not texts:
        return None
    message = "\n\n".join(texts)
    return {"type": "lab_report", "report": card, "message": message} if card else {"type": "message", "message": message}


def assemble_reply(reply: dict, tool_calls: list[ToolCall], portal_on: bool, state: dict | None = None) -> dict:
    """Attach cards built from tool output to the validated reply. An emergency reply never gets doctor cards or a proposal."""
    if reply.get("type") == "emergency" or (reply.get("type") == "medical" and reply.get("emergency", {}).get("level") == "emergency"):
        return reply
    confirm_card = proposal_reply(tool_calls, state)
    if confirm_card:
        return confirm_card
    if reply.get("type") != "medical":
        shown = record_reply(tool_calls)
        if shown:
            return shown
    cards = doctor_cards(tool_calls)
    if reply.get("type") == "medical":
        if cards:
            reply = {**reply, "doctors": cards, "booking_enabled": portal_on}
        return reply
    if cards:
        return {"type": "doctors", "doctors": cards, "booking_enabled": portal_on, "message": reply.get("message", "")}
    hospital = hospital_card(tool_calls)
    if hospital:
        return {"type": "hospital", "hospital": hospital, "message": reply.get("message", "")}
    return reply


# ---- guard against a promise instead of a lookup (spike finding `orthopedic`: "Sure, I can help you find an orthopedic doctor." and no tool call)
# Only a hint that the message asks for hospital data. It never answers anything: it makes the model look the data up once.
_DATA_QUESTION = re.compile(r"(?<![\w\u0600-\u06ff])(doctors?|dr|specialists?|appointments?|slots?|available|availability|free|hospital|address|phone|opening|hours|visiting|timings?|"
                            r"ڈاکٹر|اپائنٹمنٹ|دستیاب|ہسپتال|ایڈریس|پتہ|فون|اوقات)(?![\w\u0600-\u06ff])", re.I)
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}\b")
_ADDRESSED = re.compile(r"^\s*(?:doctor|dr\.?|ڈاکٹر)(?:\s+(?:sahab|sahib|صاحب))?\s*[,،:]", re.I)
_DATA_TOOLS = ("find_doctors", "search_doctors", "doctors_on_date", "get_slots", "next_slots", "get_hospital_info", "my_appointments", *RECORD_TOOLS, *PROPOSE_TOOLS)
REVIEW_NOTE = ("You answered without looking anything up, but the patient's message asks about doctors, availability, appointments or the hospital. "
               "Call the matching tool now (find_doctors with ONE short specialty or doctor name, get_hospital_info, my_appointments, ...) and answer from its TOOL RESULT. "
               "Do not promise to look it up later. If no listed tool can answer, say plainly that you cannot look that up.")


# Spike finding (book_tomorrow, cancel_my_appointment): "Your cancellation request has been noted. Please confirm..." with NO proposal stored. A patient who then
# replied yes would get nothing. Only a stored proposal (a propose_* tool result) may ask the patient to confirm.
_ASKS_CONFIRM = re.compile(r"\bconfirm\b|\b(?:reply|say|answer)\s+(?:with\s+)?yes\b|\b(?:request|booking)\b.{0,40}\bnoted\b|\bwould you like (?:me )?to (?:proceed|book|cancel)\b|\bshall i (?:book|cancel|go ahead|proceed)\b|\bdo you want me to (?:book|cancel|proceed)\b", re.I)
PROPOSAL_NOTE = ("Your answer asks the patient to confirm, but no proposal exists: nothing is waiting for a yes. Either call the matching propose tool now "
                 "(propose_book, propose_reschedule, propose_cancel or propose_cancel_all, with a doctor id / appointment id from a tool result) or ask for the missing detail "
                 "(which doctor, date, time or appointment). Never ask the patient to confirm unless a propose tool succeeded in this turn.")

KNOWLEDGE_NOTE = ("You answered a medical question without calling search_medical_knowledge. Call it now with a short English query (for example \"headache\"), "
                  "then answer using only the excerpts it returns. If it returns no match, answer cautiously and name no source.")


# The patient asks about their OWN records (lab bookings / reports, prescriptions, allergies). Seen in the field: the model answered with the example line
# "Here is what I found." and never called the tool, so the patient saw no list. A record answer must come from a record tool.
_RECORD_WORDS = r"(lab|labs|tests?|reports?|bookings?|prescriptions?|medicines?|medications?|allerg\w*|x-?rays?|radiology)"
_RECORD_QUESTION = re.compile(r"(?<![\w\u0600-\u06ff])(my|mera|meri|mere|booked|pending|scheduled|list)(?![\w\u0600-\u06ff]).{0,40}?(?<![\w\u0600-\u06ff])" + _RECORD_WORDS + r"(?![\w\u0600-\u06ff])"
                              r"|(میری|میرے|میرا).{0,40}?(لیب|رپورٹ|ٹیسٹ|نسخ|دوائی|الرج)", re.I)
RECORD_NOTE = ("The patient asks about their own records but you answered without calling a record tool, so nothing is shown. Call the matching tool now: "
               "list_my_lab_bookings (booked, scheduled or pending lab tests), list_my_lab_reports (ready reports), list_my_prescriptions, list_my_allergies. "
               "The app shows the list from the database; after the tool runs, answer with one short message. Never reply that you found something without calling the tool.")


def tool_review_note(user_text: str, reply: dict, tool_calls: list[ToolCall], tool_names) -> str | None:
    """A note for the model when a plain `message` answer is not backed by a tool: it promised a lookup (hospital data asked, no data tool run) or asked
    the patient to confirm with no proposal stored. None = accept the answer."""
    if reply.get("type") == "medical" and "search_medical_knowledge" in tool_names and reply.get("emergency", {}).get("level") != "emergency" \
            and not any(call.name == "search_medical_knowledge" for call in tool_calls):
        return KNOWLEDGE_NOTE        # phase 4: a medical answer written without looking anything up
    if reply.get("type") != "message":
        return None
    if any(name in tool_names for name in PROPOSE_TOOLS) and _ASKS_CONFIRM.search(str(reply.get("message") or "")) \
            and not any(call.ok and call.name in PROPOSE_TOOLS and isinstance(call.result, dict) and call.result.get("proposal_id") for call in tool_calls):
        return PROPOSAL_NOTE
    if any(name in tool_names for name in RECORD_TOOLS) and _RECORD_QUESTION.search(user_text or "") \
            and not any(call.ok and call.name in RECORD_TOOLS for call in tool_calls):
        return RECORD_NOTE
    if not any(name in tool_names for name in _DATA_TOOLS):
        return None
    if any(call.ok and call.name in _DATA_TOOLS for call in tool_calls):
        return None
    text = _ADDRESSED.sub("", user_text or "")      # "Doctor, my daughter has a fever": the patient is addressing the assistant, not asking for a doctor
    unverified_time = bool(_CLOCK.search(str(reply.get("message") or "")))      # "11:30 is free": a time stated with no tool result behind it
    return REVIEW_NOTE if _DATA_QUESTION.search(text) or unverified_time else None


# ---- guard against invented facts (spike finding: the model stated opening hours without calling get_hospital_info)
FACT_TOOLS = {"get_hospital_info", "find_doctors", "search_doctors", "doctors_on_date", "get_slots", "next_slots", "my_appointments", *RECORD_TOOLS}
_FACT_PATTERNS = (
    re.compile(r"\b\d{1,2}[:.]\d{2}\b"),                       # a clock time such as 9:00 or 10.30
    re.compile(r"\b\d{1,2}\s?(?:am|pm|a\.m\.|p\.m\.)(?![a-z])", re.I),     # 9 am
    re.compile(r"(?<!\d)(?!\d{4}-\d{2}-\d{2}(?!\d))\+?\d[\d\- ()]{7,}\d"),                      # a phone-like number
    re.compile(r"\b24\s?(?:hours|hrs|/\s?7)\b|\b24/7\b", re.I),     # "open 24 hours"
)
NO_FACTS_MESSAGE = {
    "english": "I don't have that information right now. Please call the hospital or check the Careon page.",
    "urdu": "اس وقت میرے پاس یہ معلومات نہیں ہیں۔ براہِ کرم ہسپتال کو کال کریں یا Careon کا صفحہ دیکھیں۔",
    "roman": "Is waqt mere paas yeh maloomat nahi hain. Barah-e-karam hospital ko call karein ya Careon ka page dekhein.",
}


_BOOKING_WORDS = re.compile(r"(?<![\w\u0600-\u06ff])(book|booking|appointments?|reschedule|schedule|اپائنٹمنٹ|بک|بکنگ)(?![\w\u0600-\u06ff])", re.I)


def is_booking_request(text: str) -> bool:
    return bool(_BOOKING_WORDS.search(text or ""))


def ungrounded_facts(reply: dict, tool_calls: list[ToolCall]) -> bool:
    """True when a plain `message` reply contains hours / phone-like facts although no data tool ran successfully this turn.
    Only `message` replies are checked: a medical reply may say \"within 24 hours\" as advice. The caller swaps such a reply for NO_FACTS_MESSAGE."""
    if reply.get("type") != "message":
        return False
    if any(call.ok and call.name in FACT_TOOLS for call in tool_calls):
        return False
    text = str(reply.get("message") or "")
    return any(pattern.search(text) for pattern in _FACT_PATTERNS)
