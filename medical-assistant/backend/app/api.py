from __future__ import annotations

import json
import asyncio
import logging
import re
import time
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import db
from app.core import settings
from app import agent as agent_loop, portal_flow, proposals, record_search, tools as agent_tools
from app.hospital_connector import HospitalConnector
from app.llm import chat, connectivity
from app.security import require_scope
from app.summarizer.pipeline import SummaryTimeout, markdown_hash, summarize_records
from app.summarizer.sources import CityHospitalSource

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)
NO_DATA = "I couldn't find that information in the connected records. Please check with the hospital team or connect the relevant data source."
SUMMARY_FIELDS = ["patient_overview", "chief_complaint", "medical_history", "surgical_history", "medications", "allergies", "family_history", "social_history", "vitals_and_results", "assessment_and_plan"]
NO_REPLY_MESSAGE = "I couldn't generate a reply just now. Please try sending your message again."
MODEL_DOWN_MESSAGE = "I can't reach the medical assistant model right now. Please try again shortly."


class RenameConversation(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=160)


class NewConversation(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="New conversation", max_length=160)


class MessageRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=settings.MAX_MESSAGE_CHARS)
    provider: str = Field(default="groq", pattern="^(groq|ollama)$")
    groq_model: str | None = Field(default=None, max_length=160)
    ollama_model: str | None = Field(default=None, max_length=160)
    auto_fallback: bool = True
    # NEW: text of the assistant message this one replies to (the faded "replying to" chip).
    reply_to: str | None = Field(default=None, max_length=300)
    # NEW (step 4): set by the CityHospital portal only. True = the chat page can hand a confirmed booking to the portal.
    portal_bridge: bool = False


class ActionResult(BaseModel):
    """NEW (step 4): what the portal page reports after it carried out a booking / reschedule / cancel request."""
    patient_id: str = Field(min_length=1, max_length=128)
    action_id: str = Field(min_length=1, max_length=64)
    ok: bool
    data: dict | None = None            # the portal's own appointment record when ok
    code: str | None = Field(default=None, max_length=64)   # the portal's error code when not ok


class EvaluationRequest(BaseModel):
    query: str = Field(min_length=1, max_length=settings.MAX_MESSAGE_CHARS)
    language: str = Field(pattern="^(en|ur)$")
    category: str = Field(pattern="^(triage|diseaseDetection|doctorInfo|appointment|hospitalInfo)$")
    provider: str = Field(pattern="^(groq|ollama)$")
    model: str = Field(min_length=1, max_length=160)
    labels: list[str] = Field(default_factory=list, max_length=200)


class PatientRecord(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    category: str = Field(min_length=1, max_length=60)
    content: str = Field(min_length=1, max_length=50000)
    metadata: dict = Field(default_factory=dict)


class DoctorRecord(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=160)
    specialty: str = Field(min_length=1, max_length=160)
    hospital: str = Field(min_length=1, max_length=200)
    availability: list[str] = Field(default_factory=list, max_length=100)


# NEW: common Roman Urdu words. Words that are also normal English words (main, me, do, to, or, the) are left out on purpose.
ROMAN_WORDS = frozenset(
    "kya hai hain hoon tha thi ka ki ke ko ky mera meri mere mujhe mujh humein aap aapko aapki aapka tum tumhe woh wo yeh ye "
    "dawa dawai davai batao bataiye batayen karna karo karein karen kar kiya kijiye chahiye chahta chahti chahte milega mili milta "
    "karwao karwana beti beta bachi bacha bhai behan ammi abbu bukhar dard sar seene seena kaan gala naak aankh aankhon khansi zukam "
    "ulti chakkar thakan kamzori pyas nahi nahin nai kuch kuchh mein se par pe bhi aur lekin magar ya agar jab tab kal aaj raat subah shaam "
    "din hafta haftay mahina saal thora thori zyada bohat bahut buhat bilkul abhi phir wapas waqt sahab sahib kaisa kaise kyun kyu "
    "kab kahan kaun kitna kitni lag lagta lagti lagi rahi raha rahe hota hoti hui hua gaya gayi gaye aya aayi aaya dena dedo dein lena lein "
    "chal chalta sakta sakti sakte sakta jaana jana jaye jayen rehta rehti khana khane peena peeta peeti sona sota soti uthna uthta "
    "mehsoos tabiyat tabiat theek thik achha acha bura mushkil takleef pareshani ilaaj dikhana dikhayen wala wali walay mil milna "
    "kiye kisi kis apna apni apne unka unki uska uski hamari hamara mujhay mjhe".split()
)


def language_counts(text: str) -> tuple[int, int, int]:
    """Words in Urdu script, words in Latin letters, and how many of those Latin words are Roman Urdu."""
    words = re.findall(r"[A-Za-z\u0600-\u06ff']+", text)
    urdu = [word for word in words if re.search(r"[\u0600-\u06ff]", word)]
    latin = [word.lower().strip("'") for word in words if not re.search(r"[\u0600-\u06ff]", word)]
    return len(urdu), len(latin), sum(1 for word in latin if word in ROMAN_WORDS)


def language_of(text: str) -> str:
    """Language of one message by word counts. A mixed message gets whichever style has more words."""
    urdu, latin, roman = language_counts(text)
    if urdu and urdu >= latin:
        return "urdu"
    if roman and (latin <= 3 or roman / latin >= 0.34):
        return "roman"
    return "english"


def language_is_unclear(text: str) -> bool:
    """True when the word counts do not clearly say which style dominates, so the model should decide."""
    urdu, latin, roman = language_counts(text)
    if urdu and latin:
        return abs(urdu - latin) <= max(1, (urdu + latin) // 4)
    if latin > 3 and roman:
        return 0.15 <= roman / latin < 0.6
    return False


async def detect_language(text: str, **model_options) -> str:
    """Rules first (free and instant). Only a message that is really mixed is sent to the model, and any model failure falls back to the rules."""
    guess = language_of(text)
    if not language_is_unclear(text):
        return guess
    prompt = (
        "Decide which writing style DOMINATES the patient's message. Answer with one JSON object only: {\"language\": \"english\" | \"urdu\" | \"roman\"}. "
        "english = English words; urdu = Urdu in Urdu script; roman = Urdu written in English letters (for example 'mujhe bukhar hai'). "
        "If the message mixes styles, choose the style that has the most words."
    )
    try:
        result = await chat([{"role": "system", "content": prompt}, {"role": "user", "content": text[:1000]}], max_tokens=30, json_mode=True, **model_options)
        raw = (result["text"] or "").strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        value = json.loads(raw).get("language")
        return value if value in LANGUAGE_NAMES else guess
    except Exception:
        return guess


def no_data_message(language: str) -> str:
    if language == "urdu":
        return "آپ کی منسلک معلومات میں اس سوال کا جواب موجود نہیں۔ براہِ کرم ہسپتال کی ٹیم سے رابطہ کریں یا متعلقہ ریکارڈ منسلک کروائیں۔"
    if language == "roman":
        return "Aap ke connected records mein is sawal ka jawab mojood nahi. Barah-e-karam hospital team se rabta karein ya mutaliqa record connect karwayein."
    return "I couldn't find that information in the connected records. Please check with the hospital team or connect the relevant data source."


def doctor_list(doctors: list[dict], language: str) -> str:
    if language == "urdu":
        return "دستیاب ڈاکٹر اور اوقات:\n" + "\n".join(f"• {doc['name']} — {doc['specialty']}، {doc['hospital']}؛ اوقات: {', '.join(doc['availability']) or 'فی الحال کوئی وقت دستیاب نہیں'}" for doc in doctors)
    if language == "roman":
        return "Available doctors aur slots:\n" + "\n".join(f"• {doc['name']} — {doc['specialty']}, {doc['hospital']}; waqt: {', '.join(doc['availability']) or 'filhal koi waqt available nahi'}" for doc in doctors)
    return "Available doctors and slots:\n" + "\n".join(f"• {doc['name']} — {doc['specialty']}, {doc['hospital']}; slots: {', '.join(doc['availability']) or 'none currently available'}" for doc in doctors)


def find_patient_facts(patient_id: str, question: str):
    with db.connect() as conn:
        rows = conn.execute("SELECT category, content, metadata FROM patient_records WHERE patient_id=? ORDER BY created_at DESC LIMIT 100", (patient_id,)).fetchall()
    terms = {part for part in re.findall(r"[\w\u0600-\u06ff]+", question.lower()) if len(part) > 2}
    matches = []
    for row in rows:
        content = f"{row['category']} {row['content']}".lower()
        if not terms or any(term in content for term in terms):
            matches.append({"category": row["category"], "content": row["content"], "metadata": db.json_value(row["metadata"], {})})
    return matches[:8]


def doctor_matches(question: str):
    ignored = {"what", "which", "who", "when", "where", "doctor", "doctors", "hospital", "available", "availability", "appointment", "appointments", "schedule", "slot", "slots", "book", "find", "show", "tell", "there", "with", "from", "this", "that", "have", "free", "open", "dr", "for", "the", "are", "is", "any", "at"}
    terms = {part for part in re.findall(r"[a-zA-Z]+", question.lower()) if len(part) > 2 and part not in ignored}
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM doctors").fetchall()
        booked = conn.execute("SELECT doctor_id, slot FROM appointments WHERE status='booked'").fetchall()
    occupied = {(row["doctor_id"], row["slot"]) for row in booked}
    result = []
    for row in rows:
        doctor = db.row_dict(row)
        doctor["availability"] = [slot for slot in db.json_value(doctor["availability"], []) if (doctor["id"], slot) not in occupied]
        source = f"{doctor['name']} {doctor['specialty']} {doctor['hospital']}".lower()
        if not terms or any(term in source for term in terms):
            result.append(doctor)
    return result


# ---------------------------------------------------------------- hospital connector (read-only), used by the agent tools and the booking relay
connector = HospitalConnector()   # tests replace this


REPLY_SYSTEM_PROMPT = """You are a cautious medical information assistant for a hospital. Reply with ONE JSON object only, no other text.

Use this exact JSON shape:
{
  "type": "medical" or "message",
  "message": "short text, only when type is message",
  "symptoms": ["short symptom", "..."],
  "condition": "one short sentence describing the patient's situation",
  "possible_causes": [{"name": "possible cause", "percent": 58}, {"name": "...", "percent": 24}],
  "quick_tips": ["short precaution or tip", "..."],
  "emergency": {"level": "emergency" or "see_doctor_soon" or "not_emergency", "reason": "one short sentence"},
  "follow_up_question": "one short question, or empty string"
}

Rules:
- Use type "medical" when the patient describes symptoms or asks a medical question. Fill the sections that apply and use [] or "" for the rest.
- Use type "message" for greetings, nonsense, silly text, or off-topic questions. Put a short, calm, polite reply in "message" and invite the patient to ask a medical or appointment question. Do not answer off-topic requests. Leave the other fields empty.
- Keep everything SHORT. Maximum 5 symptoms, 3 possible causes, 4 quick tips. Each item is a few words, not a full paragraph.
- Wrap the most important words in each item with **double asterisks**, for example "**stay hydrated** with small sips". Use at most one or two highlighted phrases per item.
- possible_causes are only possibilities, never a diagnosis. Each has a short "name" and a "percent" (whole number): your rough estimate of how likely that cause is among the listed ones, most likely first. The percents must add up to 100 or less. Never name a specific medicine dose.
- Never write phone numbers or emergency numbers; the app adds them. In emergency.reason just say to call for help if it gets worse.
- emergency.level: "emergency" for danger signs such as chest pain, trouble breathing, fainting, severe bleeding, signs of stroke, confusion, seizures, a very high fever in a baby, or being unable to keep fluids down. "see_doctor_soon" when symptoms are strong, last several days, or involve dehydration or dizziness. "not_emergency" otherwise.
- Never invent patient, hospital, appointment, report, prescription, medicine, doctor or schedule facts. Use only the verified patient records you are given. If information is missing, say it is unavailable.
- Write every text value in the patient's language and script, as told in the last system message. Keep the JSON keys in English.
"""

LANGUAGE_NAMES = {
    "english": "English",
    "urdu": "Urdu written in Urdu script",
    "roman": "Roman Urdu (Urdu written in English letters, for example 'aap ko bukhar hai')",
}

# Labels used when the structured reply is turned into plain text (older clients and saved history).
LABELS = {
    "english": {"symptoms": "Symptoms", "condition": "Condition", "possible_causes": "Possible causes", "quick_tips": "Quick tips", "emergency": "Emergency check",
                "levels": {"emergency": "EMERGENCY - seek care now", "see_doctor_soon": "See a doctor soon", "not_emergency": "Not an emergency right now"}},
    "urdu": {"symptoms": "علامات", "condition": "حالت", "possible_causes": "ممکنہ وجوہات", "quick_tips": "فوری مشورے", "emergency": "ایمرجنسی کی جانچ",
             "levels": {"emergency": "ایمرجنسی - فوراً طبی مدد لیں", "see_doctor_soon": "جلد ڈاکٹر کو دکھائیں", "not_emergency": "فی الحال ایمرجنسی نہیں"}},
    "roman": {"symptoms": "Alamaat", "condition": "Halat", "possible_causes": "Mumkin wajohaat", "quick_tips": "Fori mashwaray", "emergency": "Emergency check",
              "levels": {"emergency": "EMERGENCY - foran madad lein", "see_doctor_soon": "Jald doctor ko dikhayen", "not_emergency": "Filhal emergency nahi"}},
}


def clean_list(value, limit):
    """Keep only short non-empty strings, at most `limit` of them."""
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:200] for item in value if str(item).strip()][:limit]


def clean_causes(value, limit=3):
    """Possible causes as [{"name", "percent"}]. Plain strings (older replies) get percent None. Percents are clamped and scaled so they never add up to more than 100."""
    if not isinstance(value, list):
        return []
    causes = []
    for item in value:
        if isinstance(item, dict):
            name = str(item.get("name", "")).strip()[:200]
            try:
                percent = max(0, min(100, round(float(item.get("percent")))))
            except (TypeError, ValueError):
                percent = None
        else:
            name, percent = str(item).strip()[:200], None
        if name:
            causes.append({"name": name, "percent": percent})
    causes = causes[:limit]
    total = sum(item["percent"] or 0 for item in causes)
    if total > 100:
        for item in causes:
            if item["percent"] is not None:
                item["percent"] = round(item["percent"] * 100 / total)
    return causes


def parse_structured_reply(text: str):
    """Turn the model's JSON text into a safe dictionary. Returns None if it is not usable."""
    raw = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("type") == "message":
        message = str(data.get("message", "")).strip()
        return {"type": "message", "message": message} if message else None
    emergency = data.get("emergency") if isinstance(data.get("emergency"), dict) else {}
    level = emergency.get("level")
    if level not in ("emergency", "see_doctor_soon", "not_emergency"):
        level = "see_doctor_soon"
    reply = {
        "type": "medical",
        "symptoms": clean_list(data.get("symptoms"), 5),
        "condition": str(data.get("condition", "")).strip()[:300],
        "possible_causes": clean_causes(data.get("possible_causes")),
        "quick_tips": clean_list(data.get("quick_tips"), 4),
        "emergency": {"level": level, "reason": str(emergency.get("reason", "")).strip()[:300]},
        "follow_up_question": str(data.get("follow_up_question", "")).strip()[:300],
    }
    # A medical reply with no sections is not useful, unless it carries a follow-up question
    # (e.g. the patient just answered "yes"): then show that question as a plain message.
    if not (reply["symptoms"] or reply["condition"] or reply["possible_causes"] or reply["quick_tips"]):
        if reply["follow_up_question"]:
            return {"type": "message", "message": reply["follow_up_question"]}
        return None
    return reply


def safe_fallback_text(raw_text: str) -> str:
    """Text shown when the model reply could not be parsed. Raw JSON is never shown to the patient."""
    stripped = raw_text.strip()
    if stripped.startswith(("{", "[", "```")):
        try:
            data = json.loads(stripped.removeprefix("```json").removeprefix("```").removesuffix("```").strip())
        except json.JSONDecodeError:
            return NO_REPLY_MESSAGE
        if isinstance(data, dict):
            for key in ("message", "follow_up_question", "condition"):
                value = str(data.get(key) or "").strip()
                if value:
                    return value.replace("**", "")
        return NO_REPLY_MESSAGE
    return raw_text


def cause_text(item) -> str:
    """One cause for the plain-text version; also accepts the older plain-string form."""
    if isinstance(item, dict):
        return f"{item['name']} ({item['percent']}%)" if item.get("percent") is not None else item["name"]
    return str(item)


def structured_to_text(reply: dict, language: str) -> str:
    """Plain-text version of the reply. It is saved as the message text and used as chat history."""
    if reply["type"] == "message":
        return reply["message"]
    labels = LABELS[language]
    lines = []
    if reply["symptoms"]:
        lines.append(f"{labels['symptoms']}: " + "; ".join(reply["symptoms"]))
    if reply["condition"]:
        lines.append(f"{labels['condition']}: {reply['condition']}")
    if reply["possible_causes"]:
        lines.append(f"{labels['possible_causes']}: " + "; ".join(cause_text(item) for item in reply["possible_causes"]))
    if reply["quick_tips"]:
        lines.append(f"{labels['quick_tips']}: " + "; ".join(reply["quick_tips"]))
    level_text = labels["levels"][reply["emergency"]["level"]]
    lines.append(f"{labels['emergency']}: {level_text}. {reply['emergency']['reason']}".strip())
    if reply["follow_up_question"]:
        lines.append(reply["follow_up_question"])
    return "\n".join(lines).replace("**", "")


def get_history(conversation_id: str):
    with db.connect() as conn:
        rows = conn.execute("SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id", (conversation_id,)).fetchall()
    # Messages are already oldest to newest, so keep that order for the model.
    canned = {no_data_message("english"), no_data_message("urdu"), no_data_message("roman"), NO_REPLY_MESSAGE, MODEL_DOWN_MESSAGE}
    history = []
    for row in rows:
        # Skip our own "no data" style replies so the model does not copy them.
        if row["role"] == "assistant" and row["content"] in canned:
            continue
        history.append({"role": row["role"], "content": row["content"]})
    return history


@router.get("/health")
async def health():
    return {"status": "ok", "models": await connectivity()}


@router.get("/health/vector")
async def health_vector():
    """Vector database status for the portal's admin screen (counts only)."""
    from app.vector_health import vector_health

    return await vector_health()


@router.post("/evaluation/respond", dependencies=[Depends(require_scope("chat:write"))])
async def evaluation_response(payload: EvaluationRequest):
    """Generate a label prediction with a model-reported confidence distribution."""
    category_instructions = {
        "triage": "Return the most appropriate hospital department for the described symptoms.",
        "diseaseDetection": "Return the most likely disease or condition label from the symptoms.",
        "doctorInfo": "Return the matching doctor specialty or information label.",
        "appointment": "Return the appointment intent label (Book appointment, Cancel appointment, Reschedule appointment, Check availability, or View appointments).",
        "hospitalInfo": "Return the hospital information topic label.",
    }
    language_name = "Urdu" if payload.language == "ur" else "English"
    prompt = (
        "You are answering one item from a hospital research benchmark. "
        f"The question is written in {language_name}. {category_instructions[payload.category]} "
        f"Choose labels only from this category's benchmark labels: {json.dumps(payload.labels, ensure_ascii=False)}. "
        "Return a JSON object with this exact shape: {\"answer\": string, \"confidence\": number, "
        "\"candidates\": [{\"label\": string, \"confidence\": number}], \"explanation\": string}. "
        "The answer must be the single best label exactly as listed. Include up to three plausible candidate labels, "
        "ranked from most to least likely, with each confidence as a number from 0 to 1 (for example 0.75 means 75%). "
        "The first candidate must match answer. Confidence values are your estimates and should reflect uncertainty; "
        "do not present them as clinically calibrated probabilities. Give a brief evidence summary, not hidden chain-of-thought. "
        "Return only valid JSON."
    )
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": payload.query}]
    for attempt in range(2):
        try:
            result = await chat(
                messages,
                max_tokens=512,
                json_mode=True,
                provider=payload.provider,
                groq_model=payload.model if payload.provider == "groq" else None,
                ollama_model=payload.model if payload.provider == "ollama" else None,
                auto_fallback=False,
                no_timeout=True,
            )
        except Exception as exc:
            logger.exception("Evaluation generation failed for provider=%s model=%s", payload.provider, payload.model)
            raise HTTPException(503, f"The selected model request failed ({type(exc).__name__}).") from exc
        model_response = (result.get("text") or "").strip()
        if model_response:
            try:
                parsed = json.loads(model_response)
            except (json.JSONDecodeError, TypeError):
                parsed = {}
            answer = str(parsed.get("answer") or "").strip() if isinstance(parsed, dict) else ""
            candidates = parsed.get("candidates", []) if isinstance(parsed, dict) else []
            confidence_candidates = []
            if isinstance(candidates, list):
                for candidate in candidates[:3]:
                    if not isinstance(candidate, dict) or not str(candidate.get("label", "")).strip():
                        continue
                    try:
                        confidence = float(candidate.get("confidence"))
                    except (TypeError, ValueError):
                        continue
                    confidence = confidence * 100 if 0 <= confidence <= 1 else confidence
                    if 0 <= confidence <= 100:
                        confidence_candidates.append({"label": str(candidate["label"]).strip(), "confidence": round(confidence, 1)})
            try:
                confidence = float(parsed.get("confidence")) if isinstance(parsed, dict) else None
            except (TypeError, ValueError):
                confidence = None
            if confidence is not None and 0 <= confidence <= 1:
                confidence *= 100
            if confidence is None or not 0 <= confidence <= 100:
                confidence = next((entry["confidence"] for entry in confidence_candidates if entry["label"] == answer), None)
            if not answer:
                answer = confidence_candidates[0]["label"] if confidence_candidates else model_response
            if answer:
                return {"answer": answer, "model_response": model_response,
                    "explanation": str(parsed.get("explanation") or "").strip() if isinstance(parsed, dict) else "",
                    "confidence": round(confidence, 1) if confidence is not None else None,
                    "confidence_candidates": confidence_candidates,
                    "provider": result.get("provider"), "model": result.get("model"),
                    "finish_reason": result.get("finish_reason"), "usage": result.get("usage", {})}
        logger.warning("Evaluation model returned empty content; retry=%s provider=%s model=%s", attempt + 1, payload.provider, payload.model)
    raise HTTPException(502, "The selected model returned an empty answer twice. The query was not recorded as completed.")


@router.post("/chat/sessions", dependencies=[Depends(require_scope("chat:write"))])
def create_session(payload: NewConversation):
    conversation_id = str(uuid.uuid4())
    with db.connect() as conn:
        conn.execute("INSERT INTO conversations(id, patient_id, title) VALUES (?, ?, ?)", (conversation_id, payload.patient_id, payload.title))
    return {"id": conversation_id, "patient_id": payload.patient_id, "title": payload.title, "messages": []}


@router.get("/chat/sessions", dependencies=[Depends(require_scope("chat:read"))])
def list_sessions(patient_id: str):
    with db.connect() as conn:
        rows = conn.execute("SELECT id, patient_id, title, created_at, updated_at FROM conversations WHERE patient_id=? ORDER BY updated_at DESC", (patient_id,)).fetchall()
    return [dict(row) for row in rows]


@router.patch("/chat/sessions/{conversation_id}", dependencies=[Depends(require_scope("chat:write"))])
def rename_session(conversation_id: str, payload: RenameConversation):
    """NEW (step 5): the patient renames one of their own chats."""
    title = " ".join(payload.title.split())[:160]
    if not title:
        raise HTTPException(422, "The title cannot be empty.")
    with db.connect() as conn:
        found = conn.execute("SELECT id FROM conversations WHERE id=? AND patient_id=?", (conversation_id, payload.patient_id)).fetchone()
        if not found:
            raise HTTPException(404, "Conversation not found.")
        conn.execute("UPDATE conversations SET title=? WHERE id=?", (title, conversation_id))
    return {"id": conversation_id, "title": title}


@router.delete("/chat/sessions/{conversation_id}", dependencies=[Depends(require_scope("chat:write"))])
def delete_session(conversation_id: str, patient_id: str):
    """NEW (step 5): the patient deletes one of their own chats (its messages go with it)."""
    with db.connect() as conn:
        found = conn.execute("SELECT id FROM conversations WHERE id=? AND patient_id=?", (conversation_id, patient_id)).fetchone()
        if not found:
            raise HTTPException(404, "Conversation not found.")
        conn.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
        conn.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
    return {"deleted": True}


@router.get("/chat/sessions/{conversation_id}", dependencies=[Depends(require_scope("chat:read"))])
def get_session(conversation_id: str, patient_id: str):
    with db.connect() as conn:
        session = conn.execute("SELECT * FROM conversations WHERE id=? AND patient_id=?", (conversation_id, patient_id)).fetchone()
        if not session:
            raise HTTPException(404, "Conversation not found.")
        messages = conn.execute("SELECT role, content, structured, reply_to, created_at FROM messages WHERE conversation_id=? ORDER BY id", (conversation_id,)).fetchall()
    return {**dict(session), "state": db.json_value(session["state"], {}), "messages": [{**dict(row), "structured": db.json_value(row["structured"], None)} for row in messages]}


class ClientGone(Exception):
    """The browser disconnected while the model was working."""


def watched_chat_for(request: Request):
    """`chat` that stops when the browser disconnects (raises ClientGone)."""
    async def watched_chat(messages, **kwargs):
        task = asyncio.create_task(chat(messages, **kwargs))
        while not task.done():
            done, _ = await asyncio.wait({task}, timeout=0.15)
            if not done and await request.is_disconnected():
                task.cancel()
                raise ClientGone()
        return await task
    return watched_chat


def prompt_notes(payload, conversation_id: str, language: str, reply_to) -> list[dict]:
    """The messages around the patient's text: verified records first, then the history, then the language note (and the reply-to note)."""
    facts = find_patient_facts(payload.patient_id, payload.message.strip())
    evidence = "\n".join(f"{item['category']}: {item['content']}" for item in facts) or "No patient-specific source records found."
    notes = [{"role": "system", "content": f"Verified records for this patient (use only when relevant):\n{evidence}"}, *get_history(conversation_id),
             {"role": "system", "content": f"The patient's latest message is in {LANGUAGE_NAMES[language]}. Write every text value only in that language and script. Return JSON only."}]
    if reply_to:
        notes.append({"role": "system", "content": f"The patient's latest message is a direct reply to this earlier assistant message: {reply_to}"})   # the patient answered one specific earlier message
    return notes


NO_SLOTS_MESSAGE = {
    "english": "There are no free slots for that doctor in the next 30 days. You can try another doctor or another day.",
    "urdu": "اس ڈاکٹر کے اگلے 30 دنوں میں کوئی خالی وقت نہیں ہے۔ آپ کسی اور ڈاکٹر یا دن کی کوشش کر سکتے ہیں۔",
    "roman": "Is doctor ke agle 30 dinon mein koi khali waqt nahi hai. Aap kisi aur doctor ya din ki koshish kar sakte hain.",
}


async def agent_reply(request: Request, payload, conversation_id: str, language: str, portal_on: bool, reply_to, model_options: dict, state: dict | None = None):
    """(answer, structured, result) for one chat turn with the agent loop. Raises ClientGone if the browser left.
    `state` is the conversation state; booking proposals live in it and the caller saves it after the turn."""
    state = state if state is not None else {}
    if portal_on and connector.configured:     # the patient's yes / no / fixed confirm message is decided by the server, with no model call
        direct = await proposals.direct_reply(state, payload.message.strip(), patient_id=payload.patient_id, conversation_id=conversation_id, connector=connector)
        if direct is not None:
            answer, structured, direct_language = direct
            return answer, structured, {"provider": "data", "model": "", "usage": {}, "language": direct_language}

    notes = prompt_notes(payload, conversation_id, language, reply_to)
    waiting = proposals.open_note(state, payload.patient_id, conversation_id, connector.now()) if portal_on and connector.configured else None
    if waiting:
        notes.append({"role": "system", "content": waiting})
    tool_list = agent_tools.build_tools(connector=connector, portal_on=portal_on, local_doctors=doctor_matches, search=record_search.get_search_service(connector))
    tool_names = {tool.name for tool in tool_list}
    context = agent_loop.AgentContext(patient_id=str(payload.patient_id), conversation_id=conversation_id, language=language, state=state)
    try:
        run = await agent_loop.run_agent(
            chat_fn=watched_chat_for(request), system_prompt=agent_loop.build_system_prompt(tool_list, REPLY_SYSTEM_PROMPT + agent_tools.AGENT_RULES),
            history=notes, tools=tool_list, context=context, model_options=model_options,
            validate_reply=lambda reply: parse_structured_reply(json.dumps(reply)),
            review=lambda reply, calls: agent_tools.tool_review_note(payload.message, reply, calls, tool_names))
    except ClientGone:
        raise
    except Exception:
        logger.exception("Agent run failed")
        return MODEL_DOWN_MESSAGE, None, {"provider": "none", "model": "none", "usage": {}}
    result = {"provider": run.provider, "model": run.model, "usage": run.usage, "fallback_used": run.fallback_used, "fallback_reason": run.fallback_reason}
    if run.status != "final":
        return NO_REPLY_MESSAGE, None, result
    if agent_tools.ungrounded_facts(run.reply, run.tool_calls):     # spike finding: hours / phone numbers stated with no tool result are never shown
        return agent_tools.NO_FACTS_MESSAGE.get(language, agent_tools.NO_FACTS_MESSAGE["english"]), None, result
    structured = agent_tools.assemble_reply(run.reply, run.tool_calls, portal_on, state)
    if structured.get("type") == "doctors" and structured.get("doctors") and not any(d.get("slots") for d in structured["doctors"]):
        structured = {**structured, "message": NO_SLOTS_MESSAGE.get(language, NO_SLOTS_MESSAGE["english"])}     # never "please select a time" over cards that have none
    answer = structured_to_text(structured, language) if structured["type"] in ("medical", "message") else structured.get("message") or ""
    if structured["type"] == "doctors" and not answer:
        answer = doctor_list([{**d, "hospital": d["department"], "availability": [portal_flow.clock12(t) for t in d["slots"]]} for d in structured["doctors"]], language)
    return answer, structured, result


async def triage_reply(request: Request, payload, conversation_id: str, language: str, reply_to, model_options: dict):
    """AGENT_ENABLED=false: triage only. One model call with the triage prompt; no tools, so no doctors, hospital facts, records or booking."""
    messages = [{"role": "system", "content": REPLY_SYSTEM_PROMPT}, *prompt_notes(payload, conversation_id, language, reply_to)]
    try:
        result = await watched_chat_for(request)(messages, max_tokens=2000, json_mode=True, **model_options)
    except ClientGone:
        raise
    except Exception:
        return MODEL_DOWN_MESSAGE, None, {"provider": "none", "model": "none", "usage": {}}
    raw_text = (result["text"] or "").strip()
    structured = parse_structured_reply(raw_text) if raw_text else None
    if structured:
        return structured_to_text(structured, language), structured, result
    return (safe_fallback_text(raw_text) if raw_text else NO_REPLY_MESSAGE), None, result   # never raw JSON


_turn_locks: dict[str, asyncio.Lock] = {}


def turn_lock(conversation_id: str) -> asyncio.Lock:
    """One turn at a time per conversation. Without it, two overlapping messages (the patient sends again while the first is still waiting for the model)
    each load the state at the start and the slower one saves its stale copy at the end, erasing a booking proposal the other one just stored
    (seen live: "yes" then got no proposal and went to the model)."""
    return _turn_locks.setdefault(conversation_id, asyncio.Lock())


@router.post("/chat/sessions/{conversation_id}/messages", dependencies=[Depends(require_scope("chat:write"))])
async def send_message(conversation_id: str, payload: MessageRequest, request: Request):
    async with turn_lock(conversation_id):
        return await _send_message(conversation_id, payload, request)


async def _send_message(conversation_id: str, payload: MessageRequest, request: Request):
    started = time.perf_counter()
    with db.connect() as conn:
        session = conn.execute("SELECT * FROM conversations WHERE id=? AND patient_id=?", (conversation_id, payload.patient_id)).fetchone()
        if not session:
            raise HTTPException(404, "Conversation not found for this patient.")
        state = db.json_value(session["state"], {})
        reply_to = (payload.reply_to or "").strip() or None
        conn.execute("INSERT INTO messages(conversation_id, role, content, reply_to) VALUES (?, 'user', ?, ?)", (conversation_id, payload.message.strip(), reply_to))

    user_text = payload.message.strip()
    language = await detect_language(user_text, provider=payload.provider, groq_model=payload.groq_model, ollama_model=payload.ollama_model, auto_fallback=payload.auto_fallback)
    model_options = {"provider": payload.provider, "groq_model": payload.groq_model, "ollama_model": payload.ollama_model, "auto_fallback": payload.auto_fallback,
                     "fallback_timeout": settings.CHAT_FALLBACK_TIMEOUT_SECONDS}
    # With the hospital connection on and the portal bridge present, bookings go through the portal (see portal_flow.py and proposals.py).
    portal_on = bool(payload.portal_bridge and connector.configured)
    state.pop("pending_booking", None)     # the old local test booking was removed in phase 6b; a stale one from an old chat must not linger
    state.pop("portal_flow", None)         # the old typed-booking state machine was removed in phase 6b
    try:
        if settings.AGENT_ENABLED:
            answer, structured, result = await agent_reply(request, payload, conversation_id, language, portal_on, reply_to, model_options, state)
        else:
            answer, structured, result = await triage_reply(request, payload, conversation_id, language, reply_to, model_options)
    except ClientGone:
        return Response(status_code=499)
    language = result.get("language") or language
    with db.connect() as conn:
        conn.execute("INSERT INTO messages(conversation_id, role, content, structured) VALUES (?, 'assistant', ?, ?)", (conversation_id, answer, json.dumps(structured) if structured else None))
        conn.execute("UPDATE conversations SET state=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (json.dumps(state), conversation_id))
        conn.execute("UPDATE conversations SET title=? WHERE id=? AND title='New conversation'", (user_text[:60], conversation_id))
    return {"answer": answer, "structured": structured, "language": language, "response_time_ms": round((time.perf_counter() - started) * 1000), "usage": result.get("usage", {}), "provider": result.get("provider", "data"), "model": result.get("model", ""), "fallback_used": result.get("fallback_used", False), "fallback_reason": result.get("fallback_reason")}


@router.post("/chat/sessions/{conversation_id}/action-result", dependencies=[Depends(require_scope("chat:write"))])
async def action_result(conversation_id: str, payload: ActionResult):
    """NEW (step 4): store and word the outcome of a portal action. Only an action this conversation asked for can be answered, once."""
    with db.connect() as conn:
        session = conn.execute("SELECT * FROM conversations WHERE id=? AND patient_id=?", (conversation_id, payload.patient_id)).fetchone()
    if not session:
        raise HTTPException(404, "Conversation not found for this patient.")
    state = db.json_value(session["state"], {})
    outcome = await portal_flow.build_outcome(state, payload.action_id, payload.ok, payload.data, payload.code, connector, payload.patient_id)
    if outcome is None:
        raise HTTPException(409, "No waiting request with this id.")
    answer, structured, language = outcome
    with db.connect() as conn:
        conn.execute("INSERT INTO messages(conversation_id, role, content, structured) VALUES (?, 'assistant', ?, ?)", (conversation_id, answer, json.dumps(structured) if structured else None))
        conn.execute("UPDATE conversations SET state=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (json.dumps(state), conversation_id))
    return {"answer": answer, "structured": structured, "language": language}


@router.post("/integrations/patient-records", dependencies=[Depends(require_scope("records:write"))])
def add_patient_record(payload: PatientRecord):
    with db.connect() as conn:
        statement = "INSERT INTO patient_records(patient_id, category, content, metadata) VALUES (?, ?, ?, ?)"
        values = (payload.patient_id, payload.category, payload.content, json.dumps(payload.metadata))
        if getattr(conn, "is_postgres", False):
            cursor = conn.execute(f"{statement} RETURNING id", values)
            record_id = cursor.fetchone()["id"]
        else:
            cursor = conn.execute(statement, values)
            record_id = cursor.lastrowid
    return {"id": record_id, "status": "stored"}


@router.post("/integrations/doctors", dependencies=[Depends(require_scope("doctors:write"))])
def upsert_doctor(payload: DoctorRecord):
    with db.connect() as conn:
        conn.execute("INSERT INTO doctors(id, name, specialty, hospital, availability) VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, specialty=excluded.specialty, hospital=excluded.hospital, availability=excluded.availability", (payload.id, payload.name, payload.specialty, payload.hospital, json.dumps(payload.availability)))
    return {"id": payload.id, "status": "stored"}


class SummaryDocument(BaseModel):
    name: str
    content_type: str = "text/plain"
    content_base64: str


class PatientSummaryRequest(BaseModel):
    patient_id: str
    doctor_id: str | None = None
    appointment_id: str | None = None
    documents: list[SummaryDocument] | None = None
    force: bool = False


async def _summary_response(patient_id, records, force=False, source_name="patient records"):
    from app.summarizer.markdown import records_to_markdown
    markdown, sources, warnings = records_to_markdown(records)
    digest = markdown_hash(markdown)
    if not force:
        with db.connect() as conn:
            old = conn.execute("SELECT * FROM summaries WHERE patient_id=? AND source_hash=? ORDER BY created_at DESC LIMIT 1", (patient_id, digest)).fetchone()
        if old:
            metadata = db.json_value(old["metadata"], {})
            return {"id": old["id"], "patient_id": patient_id, "fields": db.json_value(old["fields"], {}), "sources": metadata.get("sources", sources), "warnings": metadata.get("warnings", warnings), "truncated": metadata.get("truncated", False), "cached": True, "generated_at": old["created_at"], "provider": metadata.get("provider"), "model": metadata.get("model"), "usage": metadata.get("usage", {})}
    try:
        result = await summarize_records(records)
    except SummaryTimeout as exc:
        logger.info("summary timed out patient_id=%s size=%s", patient_id, len(markdown))
        raise HTTPException(504, "The summary took too long. Try again.") from exc
    except Exception as exc:
        logger.info("summary failed patient_id=%s size=%s", patient_id, len(markdown))
        raise HTTPException(503, "Could not create a validated summary. Check model connectivity and try again.") from exc
    summary_id = str(uuid.uuid4())
    metadata = {key: result[key] for key in ("sources", "warnings", "truncated", "provider", "model", "usage")}
    with db.connect() as conn:
        conn.execute("INSERT INTO summaries(id, patient_id, fields, source_name, source_hash, metadata) VALUES (?, ?, ?, ?, ?, ?)", (summary_id, patient_id, json.dumps(result["fields"]), source_name, digest, json.dumps(metadata)))
    return {"id": summary_id, "patient_id": patient_id, **metadata, "cached": False, "generated_at": result["generated_at"], "fields": result["fields"]}


@router.post("/summaries/by-patient", dependencies=[Depends(require_scope("summarizer:write"))])
async def summarize_by_patient(payload: PatientSummaryRequest):
    records = {"patient": {}, "appointments": [], "prescriptions": [], "reports": [], "files": [], "patient_records": [], "documents": [item.model_dump() for item in payload.documents or []]}
    if settings.RECORD_SOURCE == "cityhospital":
        records.update(CityHospitalSource().records(payload.patient_id, payload.doctor_id, payload.appointment_id))
        records["documents"] = [item.model_dump() for item in payload.documents or []]
    return await _summary_response(payload.patient_id, records, payload.force)


class HistoryRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    complaint: str = Field(min_length=2, max_length=1000)
    mode: str = Field(default="rag_kg", pattern="^(llm|rag|rag_kg)$")
    top_k: int = Field(default=8, ge=1, le=30)
    provider: str | None = Field(default=None, pattern="^(groq|ollama)$")
    model: str | None = Field(default=None, max_length=160)


@router.post("/history/relevant-events", dependencies=[Depends(require_scope("summarizer:write"))])
async def history_relevant_events(payload: HistoryRequest):
    """Doctor decision support: which past events could be connected to the new complaint. Nothing is cached or stored."""
    from app.history.pipeline import find_relevant_events
    if settings.RECORD_SOURCE != "cityhospital":
        raise HTTPException(409, "Patient records are not connected to this assistant (RECORD_SOURCE is not cityhospital).")
    records = CityHospitalSource().records(payload.patient_id)
    options = None
    if payload.provider and payload.model:
        options = {"provider": payload.provider, "auto_fallback": False,
                   "groq_model": payload.model if payload.provider == "groq" else None,
                   "ollama_model": payload.model if payload.provider == "ollama" else None}
    try:
        return await find_relevant_events(records, payload.complaint, payload.mode, payload.top_k, options)
    except Exception as exc:
        logger.info("history analysis failed patient_id=%s", payload.patient_id)
        raise HTTPException(503, "Could not analyse this patient's history right now.") from exc


class HistorySummaryRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    format: str = Field(pattern="^(problem_based|timeline|narrative|sections)$")
    diagnoses: list[dict] = Field(default_factory=list, max_length=100)


@router.post("/history/summary", dependencies=[Depends(require_scope("summarizer:write"))])
async def history_summary(payload: HistorySummaryRequest):
    """Whole-history summary in a chosen format, using the records plus the diagnoses the doctor recorded. Nothing is cached or stored."""
    from app.history.overview import summarize_history
    if settings.RECORD_SOURCE != "cityhospital":
        raise HTTPException(409, "Patient records are not connected to this assistant (RECORD_SOURCE is not cityhospital).")
    clean = [{k: str(d.get(k) or "")[:300] for k in ("name", "status", "noted_on", "note")} for d in payload.diagnoses if str(d.get("name") or "").strip()]
    try:
        return await summarize_history(CityHospitalSource().records(payload.patient_id), clean, payload.format)
    except Exception as exc:
        logger.info("history summary failed patient_id=%s", payload.patient_id)
        raise HTTPException(503, "Could not prepare the history summary right now.") from exc


class HistoryTimelineRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)


@router.post("/history/timeline", dependencies=[Depends(require_scope("summarizer:write"))])
async def history_timeline(payload: HistoryTimelineRequest):
    """The dated event list (with ids) a patient's history analysis works on; used by admins to mark which events are relevant."""
    from app.history.timeline import build_timeline
    if settings.RECORD_SOURCE != "cityhospital":
        raise HTTPException(409, "Patient records are not connected to this assistant (RECORD_SOURCE is not cityhospital).")
    return {"events": [{**e, "text": e["text"][:300]} for e in build_timeline(CityHospitalSource().records(payload.patient_id))]}


class SummarizerEvaluationRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    provider: str = Field(pattern="^(groq|ollama)$")
    model: str = Field(min_length=1, max_length=160)


@router.post("/evaluation/summarize-patient", dependencies=[Depends(require_scope("summarizer:write"))])
async def evaluation_summarize_patient(payload: SummarizerEvaluationRequest):
    """Research evaluation only: summarize one patient with the chosen model and return the summary together with the
    source records text and the recorded items (medicines, tests, allergies) the portal scores it against.
    Nothing is cached or stored, and the doctor-facing /summaries routes are not touched."""
    from app.summarizer.markdown import records_to_markdown
    if settings.RECORD_SOURCE != "cityhospital":
        raise HTTPException(409, "Patient records are not connected to this assistant (RECORD_SOURCE is not cityhospital).")
    records = CityHospitalSource().records(payload.patient_id)
    markdown, _sources, _warnings = records_to_markdown(records)
    if not markdown.strip():
        raise HTTPException(422, "No readable patient records were found for this patient.")
    options = {"provider": payload.provider, "auto_fallback": False,
               "groq_model": payload.model if payload.provider == "groq" else None,
               "ollama_model": payload.model if payload.provider == "ollama" else None}
    try:
        result = await summarize_records(records, llm_options=options)
    except SummaryTimeout as exc:
        raise HTTPException(504, "The summary took too long.") from exc
    except Exception as exc:
        logger.info("evaluation summary failed patient_id=%s", payload.patient_id)
        raise HTTPException(503, "Could not create a validated summary with the selected model.") from exc
    clean = lambda rows, key: [str(row.get(key)).strip() for row in rows if str(row.get(key) or "").strip()]
    return {"fields": result["fields"], "markdown": markdown, "truncated": result["truncated"],
            "recorded": {"medicines": clean(records.get("prescriptions", []), "medicine"),
                         "tests": clean(records.get("reports", []), "test_name"),
                         "allergies": clean(records.get("allergies", []), "substance")}}


@router.post("/summaries", dependencies=[Depends(require_scope("summarizer:write"))])
async def summarize(patient_id: str = Form(default=""), file: UploadFile = File(...)):
    content = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {settings.MAX_UPLOAD_MB} MB limit.")
    import base64
    name = file.filename or "uploaded-record"
    result = await _summary_response(patient_id, {"documents": [{"name": name, "content_type": file.content_type or "application/octet-stream", "content_base64": base64.b64encode(content).decode()}]}, source_name=name)
    result["source_name"] = name
    return result


@router.get("/summaries/{summary_id}", dependencies=[Depends(require_scope("summarizer:read"))])
def get_summary(summary_id: str):
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM summaries WHERE id=?", (summary_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Summary not found.")
    return {**dict(row), "fields": db.json_value(row["fields"], {})}
