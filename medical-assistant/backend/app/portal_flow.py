"""Wording and relay helpers for book / reschedule / cancel from the chat, through the CityHospital portal.

Phase 6b: the typed-booking parser and state machine of steps 4-5 were removed. The agent (`agent.py`, `tools.py`) now finds the doctor or the
appointment and `proposals.py` stores the proposal and handles the patient's yes / no. What stays here:
  * the wording tables (`TEXT`, `EXTRA`, `words`, `detail_lines`, `when_text`) in English, Urdu and Roman Urdu,
  * `issue_action`: after "yes" the request goes to the portal page (postMessage), which calls its own authenticated patient endpoints
    (the portal knows who is signed in and applies every booking rule),
  * `build_outcome`: the page reports the result to `/chat/sessions/{id}/action-result`; the appointment details and the token in the final
    message come from the portal's answer, never from here.
Requests waiting for an outcome live in `state["actions"]`.
"""
from __future__ import annotations

import asyncio
import re
import uuid
from datetime import date

from app.hospital_connector import KARACHI, HospitalConnector, as_utc

YES = {"yes", "y", "yep", "confirm", "ok", "okay", "sure", "book it", "yes please", "confirm booking", "haan", "han", "haan ji", "ji", "jee", "ji haan",
       "theek hai", "thik hai", "kar do", "kardo", "جی", "ہاں", "جی ہاں", "ٹھیک ہے", "ہاں جی"}
NO = {"no", "n", "nope", "cancel", "stop", "no thanks", "dont", "don't", "nahi", "nahin", "nahi chahiye", "rehne do", "رہنے دیں", "نہیں", "نہیں شکریہ", "روکیں"}
# The portal answers with a short code; show it next to a readable sentence.
ERROR_CODES = ("SLOT_UNAVAILABLE", "SLOT_IN_PAST", "TOO_FAR_AHEAD", "PATIENT_OVERLAP", "BOOKING_LIMIT_REACHED", "DOCTOR_LIMIT_REACHED", "APPOINTMENT_LOCKED", "NOT_FOUND", "VALIDATION_ERROR", "NO_RESPONSE")

TEXT = {
    "english": {
        "when": "{date}, {time}", "doctor": "Doctor", "department": "Department", "date": "Date", "time": "Time", "room": "Room", "token": "Appointment token", "booking": "Booking no",
        "confirm_book": "I can book this appointment:", "confirm_tail": "Shall I book it? Reply yes to confirm or no to cancel.",
        "confirm_cancel": "Cancel your appointment with {doctor} on {when}? Reply yes to confirm or no to keep it.",
        "confirm_move": "Move your appointment with {doctor} from {old} to {new}? Reply yes to confirm or no to keep it.",
        "declined": "Okay, nothing was changed.", "reask": "Please reply yes or no.", "reask_pick": "Please reply with the number of the appointment.",
        "working_book": "One moment, I'm booking your appointment…", "working_cancel": "One moment, I'm cancelling your appointment…", "working_reschedule": "One moment, I'm moving your appointment…",
        "no_appts": "You have no upcoming appointments that can be changed.", "pick": "Which appointment do you mean? Reply with its number:",
        "ask_slot": "Moving your appointment with {doctor} ({when}). Which day and time would you like? For example: 2026-12-01 10:30. Free times are below.",
        "ask_time": "Here are the free times on {date}. Tell me which one you want.",
        "slot_taken": "{doctor} has no free slot at that time. The free times are below.", "none_found": "I couldn't find a free time for {doctor} in the next 30 days.",
        "ok_book": "Your appointment is booked.", "ok_reschedule": "Your appointment has been moved.", "ok_cancel": "Your appointment with {doctor} on {when} has been cancelled.",
        "failed": "The appointment was not changed. Reason: {reason}", "retry_slot": "Please choose another time.",
        "no_response": "I could not confirm the result. Please check “My appointments” before trying again, so you don't book twice.",
        "reasons": {"SLOT_UNAVAILABLE": "that time was just taken", "SLOT_IN_PAST": "that time has already passed", "TOO_FAR_AHEAD": "appointments can only be booked up to 30 days ahead",
                    "PATIENT_OVERLAP": "you already have an appointment at that time", "BOOKING_LIMIT_REACHED": "you already have the maximum of 3 upcoming appointments",
                    "APPOINTMENT_LOCKED": "this appointment can no longer be changed (you may already be checked in)", "NOT_FOUND": "the appointment or doctor was not found",
                    "VALIDATION_ERROR": "the request was not valid", "NO_RESPONSE": "no answer from the hospital system"},
        "reason_other": "the hospital system refused the request",
    },
    "urdu": {
        "when": "{date}، {time}", "doctor": "ڈاکٹر", "department": "شعبہ", "date": "تاریخ", "time": "وقت", "room": "کمرہ", "token": "اپائنٹمنٹ ٹوکن", "booking": "بکنگ نمبر",
        "confirm_book": "میں یہ اپائنٹمنٹ بک کر سکتا ہوں:", "confirm_tail": "کیا بک کر دوں؟ تصدیق کے لیے «جی» لکھیں یا منسوخ کرنے کے لیے «نہیں» لکھیں۔",
        "confirm_cancel": "کیا {doctor} کے ساتھ {when} کی اپائنٹمنٹ منسوخ کر دوں؟ تصدیق کے لیے «جی» لکھیں یا برقرار رکھنے کے لیے «نہیں» لکھیں۔",
        "confirm_move": "کیا {doctor} کے ساتھ اپائنٹمنٹ {old} سے {new} پر منتقل کر دوں؟ تصدیق کے لیے «جی» لکھیں یا برقرار رکھنے کے لیے «نہیں» لکھیں۔",
        "declined": "ٹھیک ہے، کوئی تبدیلی نہیں کی گئی۔", "reask": "براہِ کرم «جی» یا «نہیں» لکھیں۔", "reask_pick": "براہِ کرم اپائنٹمنٹ کا نمبر لکھیں۔",
        "working_book": "ایک لمحہ، آپ کی اپائنٹمنٹ بک کر رہا ہوں…", "working_cancel": "ایک لمحہ، آپ کی اپائنٹمنٹ منسوخ کر رہا ہوں…", "working_reschedule": "ایک لمحہ، آپ کی اپائنٹمنٹ منتقل کر رہا ہوں…",
        "no_appts": "آپ کی کوئی آنے والی اپائنٹمنٹ نہیں ہے جسے تبدیل کیا جا سکے۔", "pick": "آپ کون سی اپائنٹمنٹ کی بات کر رہے ہیں؟ اس کا نمبر لکھیں:",
        "ask_slot": "{doctor} کے ساتھ آپ کی اپائنٹمنٹ ({when}) منتقل کی جا رہی ہے۔ آپ کون سا دن اور وقت چاہتے ہیں؟ مثال: 2026-12-01 10:30۔ خالی اوقات نیچے ہیں۔",
        "ask_time": "{date} کے خالی اوقات یہ ہیں۔ بتائیں کون سا چاہیے۔",
        "slot_taken": "{doctor} کے پاس اس وقت کوئی جگہ خالی نہیں۔ خالی اوقات نیچے ہیں۔", "none_found": "اگلے 30 دن میں {doctor} کا کوئی خالی وقت نہیں ملا۔",
        "ok_book": "آپ کی اپائنٹمنٹ بک ہو گئی ہے۔", "ok_reschedule": "آپ کی اپائنٹمنٹ منتقل ہو گئی ہے۔", "ok_cancel": "{doctor} کے ساتھ {when} کی اپائنٹمنٹ منسوخ ہو گئی ہے۔",
        "failed": "اپائنٹمنٹ میں کوئی تبدیلی نہیں ہوئی۔ وجہ: {reason}", "retry_slot": "براہِ کرم کوئی اور وقت منتخب کریں۔",
        "no_response": "نتیجے کی تصدیق نہیں ہو سکی۔ دوبارہ کوشش سے پہلے «میری اپائنٹمنٹس» دیکھ لیں تاکہ دو بار بک نہ ہو۔",
        "reasons": {"SLOT_UNAVAILABLE": "وہ وقت ابھی کسی اور نے لے لیا", "SLOT_IN_PAST": "وہ وقت گزر چکا ہے", "TOO_FAR_AHEAD": "اپائنٹمنٹ صرف 30 دن آگے تک بک ہو سکتی ہے",
                    "PATIENT_OVERLAP": "اس وقت آپ کی پہلے سے ایک اپائنٹمنٹ ہے", "BOOKING_LIMIT_REACHED": "آپ کی پہلے ہی 3 آنے والی اپائنٹمنٹس ہیں (زیادہ سے زیادہ حد)",
                    "APPOINTMENT_LOCKED": "اس اپائنٹمنٹ کو اب تبدیل نہیں کیا جا سکتا (شاید آپ چیک اِن ہو چکے ہیں)", "NOT_FOUND": "اپائنٹمنٹ یا ڈاکٹر نہیں ملا",
                    "VALIDATION_ERROR": "درخواست درست نہیں تھی", "NO_RESPONSE": "ہسپتال کے نظام سے جواب نہیں آیا"},
        "reason_other": "ہسپتال کے نظام نے درخواست قبول نہیں کی",
    },
    "roman": {
        "when": "{date}, {time}", "doctor": "Doctor", "department": "Shobah", "date": "Tareekh", "time": "Waqt", "room": "Kamra", "token": "Appointment token", "booking": "Booking no",
        "confirm_book": "Main yeh appointment book kar sakta hoon:", "confirm_tail": "Kya book kar doon? Confirm ke liye yes likhein ya cancel ke liye no likhein.",
        "confirm_cancel": "Kya {doctor} ke saath {when} ki appointment cancel kar doon? Confirm ke liye yes likhein ya rakhne ke liye no likhein.",
        "confirm_move": "Kya {doctor} ke saath appointment {old} se {new} par move kar doon? Confirm ke liye yes likhein ya rakhne ke liye no likhein.",
        "declined": "Theek hai, kuch change nahi kiya.", "reask": "Barah-e-karam yes ya no likhein.", "reask_pick": "Barah-e-karam appointment ka number likhein.",
        "working_book": "Ek lamha, aap ki appointment book kar raha hoon…", "working_cancel": "Ek lamha, aap ki appointment cancel kar raha hoon…", "working_reschedule": "Ek lamha, aap ki appointment move kar raha hoon…",
        "no_appts": "Aap ki koi aane wali appointment nahi hai jo change ho sake.", "pick": "Aap kaun si appointment ki baat kar rahe hain? Uska number likhein:",
        "ask_slot": "{doctor} ke saath aap ki appointment ({when}) move ki ja rahi hai. Aap kaun sa din aur waqt chahte hain? Misal: 2026-12-01 10:30. Khali auqaat neeche hain.",
        "ask_time": "{date} ke khali auqaat yeh hain. Bataein kaun sa chahiye.",
        "slot_taken": "{doctor} ke paas us waqt koi jagah khali nahi. Khali auqaat neeche hain.", "none_found": "Agle 30 din mein {doctor} ka koi khali waqt nahi mila.",
        "ok_book": "Aap ki appointment book ho gayi hai.", "ok_reschedule": "Aap ki appointment move ho gayi hai.", "ok_cancel": "{doctor} ke saath {when} ki appointment cancel ho gayi hai.",
        "failed": "Appointment mein koi change nahi hua. Wajah: {reason}", "retry_slot": "Barah-e-karam koi aur waqt chunein.",
        "no_response": "Natija confirm nahi ho saka. Dobara koshish se pehle “My appointments” dekh lein taake do baar book na ho.",
        "reasons": {"SLOT_UNAVAILABLE": "woh waqt abhi kisi aur ne le liya", "SLOT_IN_PAST": "woh waqt guzar chuka hai", "TOO_FAR_AHEAD": "appointment sirf 30 din aage tak book ho sakti hai",
                    "PATIENT_OVERLAP": "us waqt aap ki pehle se ek appointment hai", "BOOKING_LIMIT_REACHED": "aap ki pehle hi 3 aane wali appointments hain (zyada se zyada hadd)",
                    "APPOINTMENT_LOCKED": "ab is appointment ko change nahi kiya ja sakta (shayad aap check-in ho chuke hain)", "NOT_FOUND": "appointment ya doctor nahi mila",
                    "VALIDATION_ERROR": "request durust nahi thi", "NO_RESPONSE": "hospital system se jawab nahi aaya"},
        "reason_other": "hospital system ne request qubool nahi ki",
    },
}


# Added in step 5 (owner rules, 2026-11-28): wording for the card based flow. Urdu / Roman Urdu wording is a draft for review.
EXTRA = {
    "english": {
        "proposal_unknown": "I can't find that request. Please tell me again what you would like to book, move or cancel.",
        "proposal_used": "That request was already sent. Please check “My appointments” to see the result.",
        "proposal_expired": "That confirmation has expired. Nothing was changed. Please ask again and I will check the free times again.",
        "proposal_changed": "That time or appointment has changed since I checked, so nothing was changed. Here are the current options.",
        "pick_cancel": "Which appointment do you want to cancel? Tap one below.", "pick_move": "Which appointment do you want to move? Tap one below.",
        "not_found": "I couldn't find an appointment that matches that. Tap the one you mean:",
        "ask_time_for": "Which time would you like with {doctor}? Tap a free time below, or type one (for example 10:30).",
        "confirm_cancel_all": "Cancel all {count} of your upcoming appointments? Please confirm.", "working_cancel_all": "One moment, I'm cancelling your appointments…",
        "ok_cancel_all": "Cancelled {count} appointment(s).", "partial_cancel_all": "Cancelled {done} of {total} appointments. These could not be cancelled: {reason}",
        "limit_pick": "You already have 3 appointments with {doctor} within 12 hours. Cancel one of these to book this time:",
        "reask_pick": "Please tap the appointment you mean.", "reason_limit": "you already have 3 appointments with this doctor within 12 hours",
    },
    "urdu": {
        "proposal_unknown": "مجھے یہ درخواست نہیں ملی۔ براہِ کرم دوبارہ بتائیں کہ آپ کیا بک، منتقل یا منسوخ کرنا چاہتے ہیں۔",
        "proposal_used": "یہ درخواست پہلے ہی بھیجی جا چکی ہے۔ نتیجہ دیکھنے کے لیے «میری اپائنٹمنٹس» دیکھیں۔",
        "proposal_expired": "اس تصدیق کی مدت ختم ہو گئی ہے۔ کوئی تبدیلی نہیں کی گئی۔ براہِ کرم دوبارہ کہیں، میں خالی اوقات دوبارہ دیکھ لوں گا۔",
        "proposal_changed": "جب سے میں نے دیکھا، وہ وقت یا اپائنٹمنٹ بدل چکی ہے، اس لیے کوئی تبدیلی نہیں کی گئی۔ موجودہ اوقات یہ ہیں۔",
        "pick_cancel": "آپ کون سی اپائنٹمنٹ منسوخ کرنا چاہتے ہیں؟ نیچے سے ایک چنیں۔", "pick_move": "آپ کون سی اپائنٹمنٹ منتقل کرنا چاہتے ہیں؟ نیچے سے ایک چنیں۔",
        "not_found": "اس سے ملتی کوئی اپائنٹمنٹ نہیں ملی۔ جس کی بات کر رہے ہیں اسے چنیں:",
        "ask_time_for": "آپ {doctor} کے ساتھ کون سا وقت چاہتے ہیں؟ نیچے سے خالی وقت چنیں یا خود لکھیں (مثال: 10:30)۔",
        "confirm_cancel_all": "کیا آپ کی تمام {count} آنے والی اپائنٹمنٹس منسوخ کر دوں؟ براہِ کرم تصدیق کریں۔", "working_cancel_all": "ایک لمحہ، آپ کی اپائنٹمنٹس منسوخ کر رہا ہوں…",
        "ok_cancel_all": "{count} اپائنٹمنٹ(س) منسوخ ہو گئیں۔", "partial_cancel_all": "{total} میں سے {done} اپائنٹمنٹس منسوخ ہوئیں۔ یہ منسوخ نہ ہو سکیں: {reason}",
        "limit_pick": "{doctor} کے ساتھ 12 گھنٹوں میں آپ کی پہلے ہی 3 اپائنٹمنٹس ہیں۔ یہ وقت بک کرنے کے لیے ان میں سے ایک منسوخ کریں:",
        "reask_pick": "براہِ کرم جس اپائنٹمنٹ کی بات ہے اسے چنیں۔", "reason_limit": "اس ڈاکٹر کے ساتھ 12 گھنٹوں میں آپ کی پہلے ہی 3 اپائنٹمنٹس ہیں",
    },
    "roman": {
        "proposal_unknown": "Mujhe yeh request nahi mili. Barah-e-karam dobara batayein ke aap kya book, move ya cancel karna chahte hain.",
        "proposal_used": "Yeh request pehle hi bheji ja chuki hai. Natija dekhne ke liye “My appointments” dekh lein.",
        "proposal_expired": "Is confirmation ki muddat khatam ho gayi hai. Kuch change nahi kiya gaya. Barah-e-karam dobara kahein, main khali auqaat dobara dekh loon ga.",
        "proposal_changed": "Jab se main ne dekha, woh waqt ya appointment badal chuki hai, is liye kuch change nahi kiya gaya. Maujooda auqaat yeh hain.",
        "pick_cancel": "Aap kaun si appointment cancel karna chahte hain? Neeche se ek chunein.", "pick_move": "Aap kaun si appointment move karna chahte hain? Neeche se ek chunein.",
        "not_found": "Is se milti koi appointment nahi mili. Jis ki baat kar rahe hain usay chunein:",
        "ask_time_for": "Aap {doctor} ke saath kaun sa waqt chahte hain? Neeche se khali waqt chunein ya khud likhein (misal: 10:30).",
        "confirm_cancel_all": "Kya aap ki tamam {count} aane wali appointments cancel kar doon? Barah-e-karam confirm karein.", "working_cancel_all": "Ek lamha, aap ki appointments cancel kar raha hoon…",
        "ok_cancel_all": "{count} appointment(s) cancel ho gayin.", "partial_cancel_all": "{total} mein se {done} appointments cancel hui. Yeh cancel na ho sakin: {reason}",
        "limit_pick": "{doctor} ke saath 12 ghanton mein aap ki pehle hi 3 appointments hain. Yeh waqt book karne ke liye in mein se ek cancel karein:",
        "reask_pick": "Barah-e-karam jis appointment ki baat hai usay chunein.", "reason_limit": "is doctor ke saath 12 ghanton mein aap ki pehle hi 3 appointments hain",
    },
}
for _language, _words in EXTRA.items():
    TEXT[_language]["reasons"]["DOCTOR_LIMIT_REACHED"] = _words.pop("reason_limit")
    TEXT[_language].update(_words)


def words(language: str) -> dict:
    return TEXT.get(language) or TEXT["english"]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip(" .!?،۔\n\t")).strip()


def has_word(lowered: str, terms) -> bool:
    return any(re.search(rf"(?<![\w\u0600-\u06ff]){re.escape(term)}(?![\w\u0600-\u06ff])", lowered) for term in terms)


def clock12(hhmm: str) -> str:
    """'14:30' -> '2:30 PM' (stored and sent as 24-hour; patients read AM / PM). Anything that is not HH:MM is returned unchanged."""
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", hhmm or "")
    if not match or int(match[1]) > 23:
        return hhmm
    hour = int(match[1])
    return f"{hour % 12 or 12}:{match[2]} {'AM' if hour < 12 else 'PM'}"


def when_text(day: str, hhmm: str, language: str) -> str:
    d = date.fromisoformat(day)
    return words(language)["when"].format(date=f"{d:%a} {d.day} {d:%b %Y}", time=clock12(hhmm))


def is_yes(lowered: str) -> bool:
    return lowered in YES or lowered.startswith(("yes,", "yes ", "haan,", "haan ", "جی،", "جی "))


def is_no(lowered: str) -> bool:
    return lowered in NO or lowered.startswith(("no,", "no ", "nahi,", "nahi ", "نہیں،", "نہیں "))


def appointment_view(a: dict) -> dict:
    return {"id": a["id"], "doctor_name": a["doctor_name"], "date": a["date"], "time": a["time"], "token_no": a.get("token_no") or "", "room": a.get("room") or "",
            "ref": a.get("booking_no") or f"APT-{a['id']:04d}"}


# ---------------------------------------------------------------- helpers
async def to(function, *args, **kwargs):
    return await asyncio.to_thread(function, *args, **kwargs)


def doctor_card(doctor: dict, day: str, slots: list[dict]) -> dict:
    return {**doctor, "date": day, "slots": [s["time"] for s in slots][:6], "room": slots[0]["room_label"] if slots else ""}


async def card_for(connector: HospitalConnector, doctor: dict, patient: int, day: date | None, ignore: int | None = None) -> dict:
    if day:
        slots = await to(connector.slots, doctor["id"], day, patient, ignore)
        return doctor_card(doctor, day.isoformat(), slots)
    found = await to(connector.next_slots, doctor["id"], patient, None, ignore) or {"date": "", "slots": []}
    return doctor_card(doctor, found["date"], found["slots"])


def detail_lines(language: str, doctor: str, department: str, day: str, hhmm: str, room: str) -> list[str]:
    w = words(language)
    lines = [f"{w['doctor']}: {doctor}"]
    if department:
        lines.append(f"{w['department']}: {department}")
    lines += [f"{w['date']}: {when_text(day, hhmm, language).split(',')[0].split('،')[0]}", f"{w['time']}: {clock12(hhmm)}"]
    if room:
        lines.append(f"{w['room']}: {room}")
    return lines


def issue_action(state: dict, action: str, params: dict, language: str, summary: dict):
    """The patient said yes: remember what was asked and hand the request to the page. One request per yes."""
    action_id = uuid.uuid4().hex
    actions = state.setdefault("actions", {})
    actions[action_id] = {"action": action, "params": params, "language": language, "summary": summary}
    while len(actions) > 20:
        actions.pop(next(iter(actions)))
    state.pop("portal_flow", None)
    return words(language)[f"working_{action}"], {"type": "portal_action", "action_id": action_id, "action": action, "params": params}


# ---------------------------------------------------------------- the outcome reported by the portal page
def local_parts(starts_at: str | None):
    if not starts_at:
        return None
    local = as_utc(starts_at).astimezone(KARACHI)
    return local.date().isoformat(), local.strftime("%H:%M")


async def build_outcome(state: dict, action_id: str, ok: bool, data: dict | None, code: str | None, connector: HospitalConnector, patient_id: str):
    """(answer, structured, language) for the outcome of a request issued earlier, or None if there is no such waiting request."""
    pending = (state.get("actions") or {}).pop(action_id, None)
    if pending is None:
        return None
    language, action, summary = pending["language"], pending["action"], pending["summary"]
    w = words(language)
    if action == "cancel_all":     # the portal cancelled each appointment separately; `data` lists the ones it cancelled and the ones it could not
        done, failed = (data or {}).get("appointments") or [], (data or {}).get("failed") or []
        views = [{"id": a.get("id"), "doctor_name": a.get("doctor_name"), "date": (local_parts(a.get("starts_at")) or ("", ""))[0], "time": (local_parts(a.get("starts_at")) or ("", ""))[1],
                  "token_no": a.get("token_no") or "", "ref": a.get("booking_no") or ""} for a in done]
        if not failed:
            return w["ok_cancel_all"].format(count=len(views)), {"type": "appointment_list", "action": "cancel_all", "appointments": views}, language
        codes = {f.get("code") for f in failed if f.get("code")}
        if codes == {"NO_RESPONSE"} and not views:
            return w["no_response"], None, language
        reason = "; ".join(sorted(w["reasons"].get(c, w["reason_other"]) for c in codes)) or w["reason_other"]
        return w["partial_cancel_all"].format(done=len(views), total=len(views) + len(failed), reason=reason), {"type": "appointment_list", "action": "cancel_all", "appointments": views}, language
    if ok:
        data = data or {}
        parts = local_parts(data.get("starts_at"))
        day, hhmm = parts if parts else (summary.get("date"), summary.get("time"))
        appointment = {"id": data.get("id"), "doctor_name": data.get("doctor_name") or summary.get("doctor_name"), "department": data.get("department") or summary.get("department") or "",
                       "date": day, "time": hhmm, "room": data.get("room_label") or summary.get("room") or "", "token_no": data.get("token_no") or "", "booking_no": data.get("booking_no") or "", "status": data.get("status") or "",
                       "patient": {"name": (data.get("patient") or {}).get("full_name") or "", "age": (data.get("patient") or {}).get("age")}}
        if action == "cancel":
            return w["ok_cancel"].format(doctor=appointment["doctor_name"], when=when_text(summary["date"], summary["time"], language)), {"type": "appointment", "action": "cancel", "appointment": appointment}, language
        lines = [w["ok_book"] if action == "book" else w["ok_reschedule"], *detail_lines(language, appointment["doctor_name"], appointment["department"], day, hhmm, appointment["room"])]
        if appointment["token_no"]:
            lines.append(f"{w['token']}: {appointment['token_no']}")
        if appointment["booking_no"]:
            lines.append(f"{w['booking']}: {appointment['booking_no']}")
        return "\n".join(lines), {"type": "appointment", "action": action, "appointment": appointment}, language

    code = code if code in ERROR_CODES else None
    reason = w["reasons"].get(code, w["reason_other"]) if code else w["reason_other"]
    if code == "NO_RESPONSE":
        return w["no_response"], None, language
    answer = w["failed"].format(reason=f"{reason}" + (f" ({code})" if code else ""))
    structured = None
    if code == "DOCTOR_LIMIT_REACHED" and action in ("book", "reschedule"):
        # Show the patient's appointments with this doctor so they can tap one to cancel (the rule: cancel one to book another).
        try:
            mine = await to(connector.appointments, int(patient_id))
            if action == "book":
                doctor_id, ignore = pending["params"]["doctor_id"], None
            else:
                current = next((a for a in mine if a["id"] == pending["params"]["appointment_id"]), None)
                doctor_id, ignore = (current["doctor_id"], current["id"]) if current else (None, None)
            same = [a for a in mine if a["doctor_id"] == doctor_id and a["id"] != ignore]
            if same:
                return w["limit_pick"].format(doctor=same[0]["doctor_name"]), {"type": "appointment_pick", "action": "cancel", "appointments": [appointment_view(a) for a in same]}, language
        except Exception:
            pass
    if code in ("SLOT_UNAVAILABLE", "SLOT_IN_PAST", "PATIENT_OVERLAP") and action in ("book", "reschedule"):
        try:
            if action == "book":
                doctor_id, name = pending["params"]["doctor_id"], summary["doctor_name"]
                ignore = None
            else:
                appointments = {a["id"]: a for a in await to(connector.appointments, int(patient_id))}
                current = appointments.get(pending["params"]["appointment_id"])
                if current is None:
                    return answer, None, language
                doctor_id, name, ignore = current["doctor_id"], current["doctor_name"], current["id"]
            card = await card_for(connector, {"id": doctor_id, "name": name, "department": summary.get("department", ""), "specialty": ""}, int(patient_id), None, ignore)
            answer, structured = f"{answer}\n{w['retry_slot']}", {"type": "doctors", "doctors": [card], "booking_enabled": True}
        except Exception:
            structured = None
    return answer, structured, language
