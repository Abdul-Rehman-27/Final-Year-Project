"""Step 4: book / reschedule / cancel an appointment from the chat, through the CityHospital portal.

How it works (owner decision, 2026-11-28):
  * This module only TALKS: it finds the doctor / appointment, proposes the change in plain text and waits for the
    patient to type yes or no. It never writes to the hospital database.
  * After "yes" it returns a `portal_action` reply. The embedded chat page hands that request to the portal page
    (postMessage), the portal page calls its own authenticated patient endpoints (the portal knows who is signed in
    and applies every booking rule), and the page reports the outcome back to `/chat/sessions/{id}/action-result`.
  * The appointment details and the token in the final message come from the portal's answer, never from here.
The conversation state lives in `state["portal_flow"]` (current step) and `state["actions"]` (requests waiting for an outcome).
"""
from __future__ import annotations

import asyncio
import re
import uuid
from datetime import date, datetime, timedelta

from app.hospital_connector import KARACHI, MAX_ADVANCE_DAYS, HospitalConnector, as_utc

YES = {"yes", "y", "yep", "confirm", "ok", "okay", "sure", "book it", "yes please", "confirm booking", "haan", "han", "haan ji", "ji", "jee", "ji haan",
       "theek hai", "thik hai", "kar do", "kardo", "جی", "ہاں", "جی ہاں", "ٹھیک ہے", "ہاں جی"}
NO = {"no", "n", "nope", "cancel", "stop", "no thanks", "dont", "don't", "nahi", "nahin", "nahi chahiye", "rehne do", "رہنے دیں", "نہیں", "نہیں شکریہ", "روکیں"}
APPT_WORDS = ("appointment", "appointments", "apointment", "appoinment", "booking", "اپائنٹمنٹ", "اپوائنٹمنٹ", "اپائنٹمنٹس", "اپائنٹمنٹز", "اپوائنٹمنٹس", "اپوائنٹمنٹز")
CANCEL_WORDS = ("cancel", "cancellation", "منسوخ", "کینسل")
RESCHEDULE_WORDS = ("reschedule", "postpone", "change", "move", "edit", "modify", "badal", "tabdeel", "تبدیل", "بدل")
BOOK_WORDS = ("book", "appointment", "schedule", "slot", "اپائنٹمنٹ", "بک")
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
NOT_NAMES = frozenset(
    "book booking appointment appointments slot slots doctor doctors dr please want need would like with for the any see can you me my on at tomorrow today "
    "morning evening afternoon visit check there have has not and from that this some kal aaj chahiye karna karo karwao mujhe hai hain ke ki ko ka mein se par "
    "mon tue wed thu fri sat sun am pm first earliest available free time day date mera meri mere apni apna kar do dein".split()
) | set(MONTHS) | set(WEEKDAYS) | {name[:3] for name in WEEKDAYS} | set(APPT_WORDS)
# Words that say WHAT to do (not WHICH doctor): never used to look for a doctor name.
INTENT_WORDS = frozenset(("cancel cancellation reschedule postpone change move edit modify remove delete all every everything mine apt token number kindly "
                         "karein karen kare karo kar dein den dijiye do sab tamam saari saray ke ki ka se ko hai hain aur appointment "
                         "کریں کر دیں دیجیے دو سب تمام ساری کی کا کے سے کو ہے ہیں اور میری میرا میرے منسوخ کینسل تبدیل منتقل").split())
ALL_WORDS = ("all", "every", "everything", "sab", "saari", "saray", "تمام", "سب", "ساری")
CONFIRM_STEPS = ("confirm_cancel", "confirm_move", "confirm_cancel_all")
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
        "pick_cancel": "Which appointment do you want to cancel? Tap one below.", "pick_move": "Which appointment do you want to move? Tap one below.",
        "not_found": "I couldn't find an appointment that matches that. Tap the one you mean:",
        "ask_time_for": "Which time would you like with {doctor}? Tap a free time below, or type one (for example 10:30).",
        "confirm_cancel_all": "Cancel all {count} of your upcoming appointments? Please confirm.", "working_cancel_all": "One moment, I'm cancelling your appointments…",
        "ok_cancel_all": "Cancelled {count} appointment(s).", "partial_cancel_all": "Cancelled {done} of {total} appointments. These could not be cancelled: {reason}",
        "limit_pick": "You already have 3 appointments with {doctor} within 12 hours. Cancel one of these to book this time:",
        "reask_pick": "Please tap the appointment you mean.", "reason_limit": "you already have 3 appointments with this doctor within 12 hours",
    },
    "urdu": {
        "pick_cancel": "آپ کون سی اپائنٹمنٹ منسوخ کرنا چاہتے ہیں؟ نیچے سے ایک چنیں۔", "pick_move": "آپ کون سی اپائنٹمنٹ منتقل کرنا چاہتے ہیں؟ نیچے سے ایک چنیں۔",
        "not_found": "اس سے ملتی کوئی اپائنٹمنٹ نہیں ملی۔ جس کی بات کر رہے ہیں اسے چنیں:",
        "ask_time_for": "آپ {doctor} کے ساتھ کون سا وقت چاہتے ہیں؟ نیچے سے خالی وقت چنیں یا خود لکھیں (مثال: 10:30)۔",
        "confirm_cancel_all": "کیا آپ کی تمام {count} آنے والی اپائنٹمنٹس منسوخ کر دوں؟ براہِ کرم تصدیق کریں۔", "working_cancel_all": "ایک لمحہ، آپ کی اپائنٹمنٹس منسوخ کر رہا ہوں…",
        "ok_cancel_all": "{count} اپائنٹمنٹ(س) منسوخ ہو گئیں۔", "partial_cancel_all": "{total} میں سے {done} اپائنٹمنٹس منسوخ ہوئیں۔ یہ منسوخ نہ ہو سکیں: {reason}",
        "limit_pick": "{doctor} کے ساتھ 12 گھنٹوں میں آپ کی پہلے ہی 3 اپائنٹمنٹس ہیں۔ یہ وقت بک کرنے کے لیے ان میں سے ایک منسوخ کریں:",
        "reask_pick": "براہِ کرم جس اپائنٹمنٹ کی بات ہے اسے چنیں۔", "reason_limit": "اس ڈاکٹر کے ساتھ 12 گھنٹوں میں آپ کی پہلے ہی 3 اپائنٹمنٹس ہیں",
    },
    "roman": {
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


def when_text(day: str, hhmm: str, language: str) -> str:
    d = date.fromisoformat(day)
    return words(language)["when"].format(date=f"{d:%a} {d.day} {d:%b %Y}", time=hhmm)


# ---------------------------------------------------------------- reading the patient's words
def parse_time(text: str) -> str | None:
    match = re.search(r"(?<![\d:])(\d{1,2}):(\d{2})\s*(am|pm)?\b", text.lower()) or re.search(r"(?<![\d:])(\d{1,2})()\s*(am|pm)\b", text.lower())
    if not match:
        return None
    hour, minute, meridian = int(match.group(1)), int(match.group(2) or 0), match.group(3)
    if meridian == "pm" and hour < 12:
        hour += 12
    if meridian == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def parse_day(text: str, today: date) -> date | None:
    lowered = text.lower()
    iso = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", lowered)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None
    month_pattern = "|".join(MONTHS)
    found = re.search(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s*({month_pattern})[a-z]*", lowered) or None
    day_number = month_name = None
    if found:
        day_number, month_name = int(found.group(1)), found.group(2)
    else:
        found = re.search(rf"({month_pattern})[a-z]*\s*(\d{{1,2}})(?!\d)", lowered)
        if found:
            month_name, day_number = found.group(1), int(found.group(2))
    if found:
        try:
            result = date(today.year, MONTHS[month_name], day_number)
            return result if result >= today else date(today.year + 1, MONTHS[month_name], day_number)
        except ValueError:
            return None
    if has_word(lowered, ("tomorrow", "kal", "کل")):
        return today + timedelta(days=1)
    if has_word(lowered, ("today", "aaj", "آج")):
        return today
    for name, index in WEEKDAYS.items():
        if has_word(lowered, (name,)):
            return today + timedelta(days=(index - today.weekday()) % 7)
    return None


def named_doctor(text: str, doctors: list[dict]) -> dict | None:
    """The doctor the message names (by NAME only; a specialty alone is not enough). None unless exactly one matches."""
    terms = [t for t in re.findall(r"[^\W\d_]+", text.lower()) if len(t) > 2 and t not in NOT_NAMES]
    if not terms:
        return None
    hits = [d for d in doctors if any(t[:5] in d["name"].lower() for t in terms)]
    return hits[0] if len(hits) == 1 else None


def wants_all(lowered: str) -> bool:
    return has_word(lowered, ALL_WORDS)


def is_yes(lowered: str) -> bool:
    return lowered in YES or lowered.startswith(("yes,", "yes ", "haan,", "haan ", "جی،", "جی "))


def is_no(lowered: str) -> bool:
    return lowered in NO or lowered.startswith(("no,", "no ", "nahi,", "nahi ", "نہیں،", "نہیں "))


def intent_of(lowered: str) -> str | None:
    reference = bool(re.search(r"\bapt-?\d+\b", lowered))
    if has_word(lowered, CANCEL_WORDS) and (has_word(lowered, APPT_WORDS) or reference):
        return "cancel_all" if wants_all(lowered) else "cancel"
    if has_word(lowered, RESCHEDULE_WORDS) and (has_word(lowered, APPT_WORDS) or has_word(lowered, ("reschedule",))):
        return "reschedule"
    return None


def name_terms(text: str) -> list[str]:
    return [t for t in re.findall(r"[^\W\d_]+", text.lower()) if len(t) > 2 and t not in NOT_NAMES and t not in INTENT_WORDS]


def match_appointments(user_text: str, appointments: list[dict], today: date):
    """(matches, used): the appointments the words point at, and whether the words named anything specific
    (booking no. like APT-0008, token like C-04, doctor name, date or time). A name / date / time that matches nothing gives NO match."""
    lowered = user_text.lower()
    matches, used = list(appointments), False
    booking = re.search(r"\bapt-?0*(\d+)\b", lowered)
    if booking:
        used, matches = True, [a for a in matches if a["id"] == int(booking.group(1))]
    token = re.search(r"(?<![\w-])([a-z])-?(\d{1,3})(?![\w:])", lowered)
    if token and not booking:      # a token like C-04 or A025: compare letter + number, ignoring zeros and dashes
        def key(value):
            found = re.fullmatch(r"([a-z])-?0*(\d+)", (value or "").lower())
            return (found.group(1), int(found.group(2))) if found else None
        wanted = key(f"{token.group(1)}{token.group(2)}")
        if any(key(a.get("token_no")) == wanted for a in appointments):
            used, matches = True, [a for a in matches if key(a.get("token_no")) == wanted]
    terms = [] if booking else name_terms(user_text)     # with an APT reference the other words only add wording (doctor, date, time), not meaning
    if terms:
        used, matches = True, [a for a in matches if any(t[:5] in a["doctor_name"].lower() for t in terms)]
    day, hhmm = (None, None) if booking else (parse_day(user_text, today), parse_time(user_text))
    if day:
        used, matches = True, [a for a in matches if a["date"] == day.isoformat()]
    if hhmm:
        used, matches = True, [a for a in matches if a["time"] == hhmm]
    return matches, used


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


def doctors_reply(text: str, card: dict):
    return text, {"type": "doctors", "doctors": [card], "booking_enabled": True}


def detail_lines(language: str, doctor: str, department: str, day: str, hhmm: str, room: str) -> list[str]:
    w = words(language)
    lines = [f"{w['doctor']}: {doctor}"]
    if department:
        lines.append(f"{w['department']}: {department}")
    lines += [f"{w['date']}: {when_text(day, hhmm, language).split(',')[0].split('،')[0]}", f"{w['time']}: {hhmm}"]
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


# ---------------------------------------------------------------- the conversation
async def handle(user_text: str, language: str, patient_id: str, state: dict, connector: HospitalConnector):
    """(answer, structured, language) when this message belongs to booking / changing / cancelling, else None.
    Short answers (yes / no / a number) are written in the language the conversation started in, even if they look like English."""
    if not connector.configured or not str(patient_id).isdigit():
        return None
    flow = state.get("portal_flow")
    short = norm(user_text)
    tapped_card = bool(re.search(r"\bapt-?\d+\b", short))      # a tapped appointment card sends a message with the APT reference
    if flow and flow.get("language") and (is_yes(short) or is_no(short) or tapped_card or re.fullmatch(r"\d{1,2}", short)):
        language = flow["language"]
    reply = await _handle(user_text, language, patient_id, state, connector)
    if reply is None:
        return None
    if state.get("portal_flow") is not None:
        state["portal_flow"].setdefault("language", language)
    return (*reply, language)


async def _handle(user_text: str, language: str, patient_id: str, state: dict, connector: HospitalConnector):
    patient = int(patient_id)
    lowered = norm(user_text)
    today = connector.now().astimezone(KARACHI).date()
    flow = state.get("portal_flow")
    intent = intent_of(lowered)
    answering_confirmation = bool(flow) and flow["step"] in CONFIRM_STEPS and (is_yes(lowered) or is_no(lowered))
    if flow and (intent is None or answering_confirmation):
        reply = await step(flow, user_text, lowered, language, patient, state, connector, today)
        if reply is not None:
            return reply
        flow = state.get("portal_flow")
    if intent:
        state.pop("portal_flow", None)
        return await start_change(intent, user_text, language, patient, state, connector, today)
    if flow:
        return None
    return await maybe_book(user_text, lowered, language, patient, state, connector, today)


def book_now(doctor: dict, day: date, slot: dict, language: str, state: dict):
    """Doctor, day and time are all known: book at once (no yes / no). The portal still applies every rule."""
    summary = {"doctor_name": doctor["name"], "department": doctor.get("department", ""), "date": day.isoformat(), "time": slot["time"], "room": slot.get("room_label", "")}
    return issue_action(state, "book", {"doctor_id": doctor["id"], "date": day.isoformat(), "time": slot["time"]}, language, summary)


async def book_or_ask(doctor: dict, day: date | None, hhmm: str | None, language: str, patient: int, state: dict, connector: HospitalConnector, today: date):
    """Doctor known. With a time: book it (on the given day, or the first day it is free). Without a time: ask for it and show the free times."""
    w = words(language)
    if hhmm:
        for candidate in ([day] if day else [today + timedelta(days=offset) for offset in range(MAX_ADVANCE_DAYS + 1)]):
            slots = await to(connector.slots, doctor["id"], candidate, patient)
            chosen = next((s for s in slots if s["time"] == hhmm), None)
            if chosen:
                return book_now(doctor, candidate, chosen, language, state)
        return doctors_reply(w["slot_taken"].format(doctor=doctor["name"]), await card_for(connector, doctor, patient, day))
    card = await card_for(connector, doctor, patient, day)
    if not card["slots"]:
        return doctors_reply(w["slot_taken" if day else "none_found"].format(doctor=doctor["name"]), card)
    state["portal_flow"] = {"step": "book_time", "doctor": {k: doctor.get(k, "") for k in ("id", "name", "department", "specialty")}, "day": day.isoformat() if day else None, "tries": 0}
    return doctors_reply(w["ask_time_for"].format(doctor=doctor["name"]), card)


async def maybe_book(user_text, lowered, language, patient, state, connector, today):
    """Typed booking request that names one doctor, e.g. \"Book Dr. Sana Malik on 2026-11-30 at 10:00\". A time is booked at once; no time: ask."""
    if not has_word(lowered, BOOK_WORDS) or is_yes(lowered) or is_no(lowered):
        return None
    doctor = named_doctor(user_text, await to(connector.doctors))
    if doctor is None:
        return None
    return await book_or_ask(doctor, parse_day(user_text, today), parse_time(user_text), language, patient, state, connector, today)


async def start_change(intent: str, user_text: str, language: str, patient: int, state: dict, connector: HospitalConnector, today: date):
    w = words(language)
    appointments = await to(connector.appointments, patient)
    if not appointments:
        return w["no_appts"], None
    matches, used = match_appointments(user_text, appointments, today)
    if intent == "cancel_all":
        chosen = matches if used else appointments          # "cancel all my appointments" / "cancel all with Dr. X" / "...on Monday"
        if not chosen:
            return pick_cards(w["not_found"], "cancel", appointments, state)
        state["portal_flow"] = {"step": "confirm_cancel_all", "ids": [a["id"] for a in chosen], "tries": 0}
        return w["confirm_cancel_all"].format(count=len(chosen)), {"type": "confirm_cancel_all", "appointments": [appointment_view(a) for a in chosen]}
    if used and len(matches) == 1:
        return await after_pick(intent, matches[0], language, patient, state, connector)
    if not used and len(appointments) == 1:
        return await after_pick(intent, appointments[0], language, patient, state, connector)
    if used and not matches:
        return pick_cards(w["not_found"], intent, appointments, state)
    return pick_cards(w["pick_cancel"] if intent == "cancel" else w["pick_move"], intent, matches if used else appointments, state)


def pick_cards(text: str, intent: str, appointments: list[dict], state: dict):
    """The patient taps an appointment card instead of typing a number."""
    state["portal_flow"] = {"step": "pick", "intent": intent, "ids": [a["id"] for a in appointments], "tries": 0}
    return text, {"type": "appointment_pick", "action": intent, "appointments": [appointment_view(a) for a in appointments]}


async def after_pick(intent: str, appointment: dict, language: str, patient: int, state: dict, connector: HospitalConnector):
    w = words(language)
    when = when_text(appointment["date"], appointment["time"], language)
    if intent == "cancel":      # the appointment is clearly identified: cancel at once, no confirmation
        summary = {"doctor_name": appointment["doctor_name"], "date": appointment["date"], "time": appointment["time"], "room": appointment["room"]}
        return issue_action(state, "cancel", {"appointment_id": appointment["id"]}, language, summary)
    state["portal_flow"] = {"step": "slot", "appointment": appointment, "tries": 0}
    doctor = {"id": appointment["doctor_id"], "name": appointment["doctor_name"], "department": "", "specialty": ""}
    card = await card_for(connector, doctor, patient, None, appointment["id"])
    return doctors_reply(w["ask_slot"].format(doctor=appointment["doctor_name"], when=when), card)


def retry(flow: dict, state: dict, text: str, language: str, lowered: str):
    """Not understood: ask once more; if still not understood (or it is clearly a new booking request) leave the flow."""
    if flow.get("tries", 0) >= 1 or has_word(lowered, BOOK_WORDS):
        state.pop("portal_flow", None)
        return None
    flow["tries"] = flow.get("tries", 0) + 1
    return text, None


async def step(flow, user_text, lowered, language, patient, state, connector, today):
    w = words(language)
    name = flow["step"]
    if name in ("confirm_cancel", "confirm_move", "confirm_cancel_all"):
        if is_no(lowered):
            state.pop("portal_flow", None)
            return w["declined"], None
        if not is_yes(lowered):
            return retry(flow, state, w["reask"], language, lowered)
        if name == "confirm_cancel_all":
            current = {a["id"]: a for a in await to(connector.appointments, patient)}
            ids = [i for i in flow["ids"] if i in current]
            if not ids:
                state.pop("portal_flow", None)
                return w["no_appts"], None
            return issue_action(state, "cancel_all", {"appointment_ids": ids}, language, {"count": len(ids), "appointments": [appointment_view(current[i]) for i in ids]})
        appointment = flow["appointment"]
        summary = {"doctor_name": appointment["doctor_name"], "date": appointment["date"], "time": appointment["time"], "room": appointment["room"]}
        if name == "confirm_cancel":
            return issue_action(state, "cancel", {"appointment_id": appointment["id"]}, language, summary)
        summary |= {"old_date": appointment["date"], "old_time": appointment["time"], "date": flow["date"], "time": flow["time"], "room": flow["room"]}
        return issue_action(state, "reschedule", {"appointment_id": appointment["id"], "date": flow["date"], "time": flow["time"]}, language, summary)

    if name == "book_time":      # the patient was asked for a time with this doctor
        if is_no(lowered):
            state.pop("portal_flow", None)
            return w["declined"], None
        doctor = flow["doctor"]
        said_day, hhmm = parse_day(user_text, today), parse_time(user_text)
        if said_day is None and hhmm is None:
            return retry(flow, state, w["ask_time_for"].format(doctor=doctor["name"]), language, lowered)
        day = said_day or (date.fromisoformat(flow["day"]) if flow.get("day") else None)
        return await book_or_ask(doctor, day, hhmm, language, patient, state, connector, today)

    if name == "pick":
        if is_no(lowered):
            state.pop("portal_flow", None)
            return w["declined"], None
        current = {a["id"]: a for a in await to(connector.appointments, patient)}
        options = [current[i] for i in flow["ids"] if i in current]
        if flow["intent"] == "cancel" and wants_all(lowered) and options:
            state["portal_flow"] = {"step": "confirm_cancel_all", "ids": [a["id"] for a in options], "tries": 0}
            return w["confirm_cancel_all"].format(count=len(options)), {"type": "confirm_cancel_all", "appointments": [appointment_view(a) for a in options]}
        chosen = None
        number = re.fullmatch(r"(?:no\.?\s*|number\s*|#)?(\d{1,2})", lowered)
        if number and 1 <= int(number.group(1)) <= len(options):
            chosen = options[int(number.group(1)) - 1]
        else:
            matches, used = match_appointments(user_text, options, today)
            if used and len(matches) == 1:
                chosen = matches[0]
        if chosen is None:
            return retry(flow, state, w["reask_pick"], language, lowered)
        return await after_pick(flow["intent"], chosen, language, patient, state, connector)

    if name == "slot":
        if lowered in NO:
            state.pop("portal_flow", None)
            return w["declined"], None
        appointment = flow["appointment"]
        doctor = {"id": appointment["doctor_id"], "name": appointment["doctor_name"], "department": "", "specialty": ""}
        day, hhmm = parse_day(user_text, today), parse_time(user_text)
        if has_word(lowered, ("first", "earliest", "pehla", "جلد")) or (day is None and hhmm is None):
            if not has_word(lowered, ("first", "earliest", "pehla", "جلد")):
                return retry(flow, state, w["ask_slot"].format(doctor=appointment["doctor_name"], when=when_text(appointment["date"], appointment["time"], language)), language, lowered)
            card = await card_for(connector, doctor, patient, None, appointment["id"])
            if not card["slots"]:
                return doctors_reply(w["none_found"].format(doctor=doctor["name"]), card)
            day, hhmm = date.fromisoformat(card["date"]), card["slots"][0]
        if hhmm is None:
            card = await card_for(connector, doctor, patient, day, appointment["id"])
            return doctors_reply(w["ask_time"].format(date=when_text(day.isoformat(), "", language).split(",")[0].split("،")[0]) if card["slots"] else w["slot_taken"].format(doctor=doctor["name"]), card)
        days = [day] if day else [today + timedelta(days=i) for i in range(MAX_ADVANCE_DAYS + 1)]
        for candidate in days:
            slots = await to(connector.slots, doctor["id"], candidate, patient, appointment["id"])
            match = next((s for s in slots if s["time"] == hhmm), None)
            if match:
                flow.update({"step": "confirm_move", "date": candidate.isoformat(), "time": hhmm, "room": match["room_label"], "tries": 0})
                old, new = when_text(appointment["date"], appointment["time"], language), when_text(candidate.isoformat(), hhmm, language)
                return w["confirm_move"].format(doctor=appointment["doctor_name"], old=old, new=new), {"type": "confirm", "action": "reschedule", "appointment": {
                    "doctor_name": appointment["doctor_name"], "old_date": appointment["date"], "old_time": appointment["time"], "date": candidate.isoformat(), "time": hhmm, "room": match["room_label"]}}
        card = await card_for(connector, doctor, patient, day, appointment["id"])
        return doctors_reply(w["slot_taken"].format(doctor=doctor["name"]), card)
    state.pop("portal_flow", None)
    return None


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
                state["portal_flow"] = {"step": "pick", "intent": "cancel", "ids": [a["id"] for a in same], "tries": 0, "language": language}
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
                state["portal_flow"] = {"step": "slot", "appointment": current, "tries": 0}
            card = await card_for(connector, {"id": doctor_id, "name": name, "department": summary.get("department", ""), "specialty": ""}, int(patient_id), None, ignore)
            answer, structured = f"{answer}\n{w['retry_slot']}", {"type": "doctors", "doctors": [card], "booking_enabled": True}
        except Exception:
            structured = None
    return answer, structured, language
