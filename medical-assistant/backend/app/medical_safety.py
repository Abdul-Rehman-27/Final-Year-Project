"""Phase 2 (plan): emergency check, conversational clarification, conversation state and the response-mode gate.

Response modes (plan section 1):
  A  {"type": "message",   "message": "..."}                         clarification / ordinary chat. NEVER carries a card, causes, doctors or a follow-up field.
  B  {"type": "medical",   ...}                                      only when the gate says `ready` (enough information, no emergency).
  C  {"type": "emergency", "message": "...", "emergency": {...}}     server-written, localised, no model call, never delayed by a question.

Rules enforced here (requirements, not options):
- Emergency signals are checked on EVERY patient message, before any clarification.
- A clarifying question is a plain message, asked one at a time, in the patient's language, written by the server (templates below): the model cannot
  turn a vague message into a card because it is not called until the information is complete.
- Required information before a medical reply: REQUIRED_FIELDS. No fixed number of rounds: every field is asked at most once per episode;
  a patient who answers "I don't know" has answered, and the turn goes on. Whatever the patient writes in answer to a question is kept as THEIR words.
- Nothing is invented: a field the patient never stated stays None.
- State lives in the existing conversation state (`conversations.state`) under CONTEXT_KEY and is saved by the caller.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field

from app import model_understanding
from app.core import settings
from app.query_understanding import SYMPTOM_FLOW_INTENTS, Understanding, understand

logger = logging.getLogger(__name__)

CONTEXT_KEY = "medical_context"
REQUIRED_FIELDS = ("symptoms", "duration", "details")   # information needed before a medical reply (plan: "enough relevant information")
# "details" = severity plus associated symptoms, asked once with examples that fit the main symptom. It is skipped when the patient already
# gave a severity and more than one symptom. Any answer (also "no") completes it: the patient's own words are passed on to the model.
MAX_ANSWER_WORDS = 20                        # a reply to a clarification question longer than this is read as a new message, not as the answer

QUESTIONS = {
    "duration": {
        "english": "How long have you been experiencing these symptoms?",
        "urdu": "آپ کو یہ علامات کتنے عرصے سے ہیں؟",
        "roman": "Aap ko yeh alamaat kitne arsay se hain?",
    },
    "symptoms": {
        "english": "I'm sorry you're not feeling well. What symptoms are you having, or which illness would you like to know about?",
        "urdu": "مجھے افسوس ہے کہ آپ کی طبیعت ٹھیک نہیں۔ آپ کو کیا علامات یا تکلیف ہے، یا آپ کس بیماری کے بارے میں جاننا چاہتے ہیں؟",
        "roman": "Mujhe afsos hai ke aap ki tabiyat theek nahi. Aap ko kya alamaat ya takleef hain, ya aap kis bemari ke baare mein janna chahte hain?",
    },
}
DETAILS_QUESTION = {
    "english": "Thanks. How bad is it (mild, moderate or severe), and do you have any other symptoms, such as {examples}? If not, just say no.",
    "urdu": "شکریہ۔ تکلیف کتنی ہے (ہلکی، درمیانی یا شدید)، اور کیا کوئی اور علامات بھی ہیں، جیسے {examples}؟ اگر نہیں تو بس 'نہیں' لکھ دیں۔",
    "roman": "Shukriya. Takleef kitni hai (halki, darmiyani ya shadeed), aur kya koi aur alamaat bhi hain, jaise {examples}? Agar nahi, to bas 'nahi' likh dein.",
}
# Associated symptoms worth asking about for each main symptom (keys = canonical names from query_understanding / specialty_mapping).
ASSOCIATED = {
    "headache": ("fever, vomiting, blurred vision or a stiff neck", "بخار، الٹی، دھندلا نظر آنا یا گردن اکڑنا", "bukhar, ulti, nazar dhundli hona ya gardan akarna"),
    "fever": ("chills, cough, body aches, burning urine or a rash", "سردی لگنا، کھانسی، جسم میں درد، پیشاب میں جلن یا دانے", "thand lagna, khansi, jism mein dard, peshab mein jalan ya daane"),
    "cough": ("fever, phlegm, chest pain or shortness of breath", "بخار، بلغم، سینے میں درد یا سانس پھولنا", "bukhar, balgham, seene mein dard ya saans phoolna"),
    "sore throat": ("fever, difficulty swallowing or a cough", "بخار، نگلنے میں مشکل یا کھانسی", "bukhar, nigalne mein mushkil ya khansi"),
    "runny nose or cold": ("fever, sore throat or cough", "بخار، گلا خراب یا کھانسی", "bukhar, gala kharab ya khansi"),
    "stomach pain": ("vomiting, diarrhoea, fever, or where exactly the pain is", "الٹی، دست، بخار، یا درد پیٹ میں کس جگہ ہے", "ulti, dast, bukhar, ya dard pait mein kis jagah hai"),
    "nausea or vomiting": ("stomach pain, diarrhoea, fever or dizziness", "پیٹ درد، دست، بخار یا چکر", "pait dard, dast, bukhar ya chakkar"),
    "diarrhoea": ("fever, vomiting, blood in the stool or stomach cramps", "بخار، الٹی، پاخانے میں خون یا پیٹ میں مروڑ", "bukhar, ulti, pakhanay mein khoon ya pait mein marore"),
    "dizziness": ("headache, fainting, ringing in the ears or vomiting", "سر درد، بے ہوشی، کانوں میں آواز یا الٹی", "sar dard, behoshi, kaanon mein awaz ya ulti"),
    "weakness or tiredness": ("fever, weight loss, breathlessness or pale skin", "بخار، وزن کم ہونا، سانس پھولنا یا رنگ پیلا ہونا", "bukhar, wazan kam hona, saans phoolna ya rang peela hona"),
    "back pain": ("pain going down a leg, numbness, fever or trouble passing urine", "ٹانگ میں جاتا درد، سن ہونا، بخار یا پیشاب میں مشکل", "taang mein jata dard, sunn hona, bukhar ya peshab mein mushkil"),
    "joint pain": ("swelling, redness, morning stiffness or fever", "سوجن، لالی، صبح اکڑاہٹ یا بخار", "sujan, laali, subah akraahat ya bukhar"),
    "body ache": ("fever, chills, tiredness or a rash", "بخار، سردی لگنا، تھکن یا دانے", "bukhar, thand lagna, thakan ya daane"),
    "rash or itching": ("fever, swelling, or a new food or medicine", "بخار، سوجن، یا کوئی نئی خوراک یا دوائی", "bukhar, sujan, ya koi nayi khuraak ya dawai"),
    "burning urine": ("fever, back pain, passing urine often or blood in the urine", "بخار، کمر درد، بار بار پیشاب یا پیشاب میں خون", "bukhar, kamar dard, baar baar peshab ya peshab mein khoon"),
    "ear pain": ("fever, discharge from the ear or hearing loss", "بخار، کان سے پانی آنا یا کم سنائی دینا", "bukhar, kaan se pani aana ya kam sunayi dena"),
    "eye problem": ("redness, pain, discharge or blurred vision", "لالی، درد، پانی آنا یا دھندلا نظر آنا", "laali, dard, pani aana ya dhundla nazar aana"),
    "acidity": ("burning in the chest, sour taste, vomiting or black stools", "سینے میں جلن، کھٹا ذائقہ، الٹی یا کالا پاخانہ", "seene mein jalan, khatta zaiqa, ulti ya kaala pakhana"),
    "constipation": ("stomach pain, bloating, blood in the stool or weight loss", "پیٹ درد، پیٹ پھولنا، پاخانے میں خون یا وزن کم ہونا", "pait dard, pait phoolna, pakhanay mein khoon ya wazan kam hona"),
}
DEFAULT_ASSOCIATED = ("fever, vomiting, pain or difficulty breathing", "بخار، الٹی، درد یا سانس لینے میں مشکل", "bukhar, ulti, dard ya saans lene mein mushkil")
_LANG_INDEX = {"english": 0, "urdu": 1, "roman": 2}


def details_question(ctx: dict, language: str) -> str:
    examples = next((ASSOCIATED[name] for name in ctx.get("symptoms") or [] if name in ASSOCIATED), DEFAULT_ASSOCIATED)
    language = language if language in DETAILS_QUESTION else "english"
    return DETAILS_QUESTION[language].format(examples=examples[_LANG_INDEX[language]])


def question_for(field_name: str, ctx: dict, language: str) -> str:
    if field_name == "details":
        return details_question(ctx, language)
    return QUESTIONS[field_name][language if language in QUESTIONS[field_name] else "english"]


EMERGENCY_TEXT = {
    "english": {"reason": "You described warning signs that need urgent care.",
                "message": "What you describe could be an emergency. Please call your local emergency number or go to the nearest emergency department right now. If someone is with you, ask them to stay with you and help. Do not wait for an appointment."},
    "urdu": {"reason": "آپ نے ایسی علامات بتائی ہیں جن کے لیے فوری طبی مدد ضروری ہے۔",
             "message": "آپ جو بتا رہے ہیں وہ ایمرجنسی ہو سکتی ہے۔ براہِ کرم ابھی اپنے مقامی ایمرجنسی نمبر پر کال کریں یا قریبی ایمرجنسی ڈیپارٹمنٹ پہنچیں۔ اگر کوئی آپ کے ساتھ ہے تو اسے ساتھ رہنے اور مدد کرنے کو کہیں۔ اپائنٹمنٹ کا انتظار نہ کریں۔"},
    "roman": {"reason": "Aap ne aisi alamaat bataee hain jin ke liye foran tibbi madad zaroori hai.",
              "message": "Aap jo bata rahe hain woh emergency ho sakti hai. Barah-e-karam abhi apne maqami emergency number par call karein ya qareebi emergency department pohanchein. Agar koi aap ke saath hai to usay saath rehne aur madad karne ko kahein. Appointment ka intezar na karein."},
}
# Self-harm: warm, no question (a question pulls the person deeper), no agreement with the wish, one concrete step now. DRAFT wording: needs clinician and native-speaker review.
EMERGENCY_TEXT["self_harm"] = {
    "english": {"reason": "You said something that suggests you may be thinking of harming yourself.",
                "message": "I'm really sorry you are in this much pain, and I'm glad you told me. Your safety matters right now. Please call your local emergency number or go to the nearest emergency department now, or call someone you trust and ask them to come and stay with you. If you can, move away from anything you could use to hurt yourself. You do not have to face this alone."},
    "urdu": {"reason": "آپ نے ایسی بات کہی ہے جس سے لگتا ہے کہ آپ خود کو نقصان پہنچانے کا سوچ رہے ہیں۔",
             "message": "مجھے بہت افسوس ہے کہ آپ اتنی تکلیف میں ہیں، اور مجھے خوشی ہے کہ آپ نے مجھے بتایا۔ اس وقت آپ کی حفاظت سب سے اہم ہے۔ براہِ کرم ابھی اپنے مقامی ایمرجنسی نمبر پر کال کریں یا قریبی ایمرجنسی ڈیپارٹمنٹ جائیں، یا کسی قابلِ اعتماد شخص کو فون کر کے کہیں کہ وہ آپ کے پاس آ جائے اور آپ کے ساتھ رہے۔ اگر ہو سکے تو ایسی کسی بھی چیز سے دور ہو جائیں جس سے آپ خود کو نقصان پہنچا سکیں۔ آپ کو یہ اکیلے برداشت نہیں کرنا۔"},
    "roman": {"reason": "Aap ne aisi baat kahi hai jis se lagta hai ke aap khud ko nuqsan pohanchane ka soch rahe hain.",
              "message": "Mujhe bohat afsos hai ke aap itni takleef mein hain, aur mujhe khushi hai ke aap ne mujhe bataya. Is waqt aap ki hifazat sab se zaroori hai. Barah-e-karam abhi apne maqami emergency number par call karein ya qareebi emergency department jayein, ya kisi qabil-e-aitmaad shakhs ko phone kar ke kahein ke woh aap ke paas aa jaye aur aap ke saath rahe. Agar ho sake to aisi kisi bhi cheez se door ho jayein jis se aap khud ko nuqsan pohancha sakein. Aap ko yeh akelay bardasht nahi karna."},
}
EMERGENCY_CHECK_PROMPT = (
    "Emergency check. Read the patient's message (English, Urdu, or Urdu written in English letters) and decide whether it describes a possibly life-threatening situation that needs emergency help NOW, "
    "for the patient or for someone else. Examples: chest pressure or heaviness, trouble breathing, choking, blue lips, fainting or not responding, a seizure, stroke signs, heavy bleeding, vomiting blood, "
    "a sudden worst-ever headache, a head injury with drowsiness or vomiting, poisoning or an overdose, a severe allergic reaction, a limp or feverish newborn, a hard painful belly, heavy bleeding in pregnancy, "
    "numbness of an arm with chest tightness, or a feeling of being about to die. Answer \"self_harm\" if the person talks about ending their life, wanting to die or hurting themselves. "
    "Ordinary or mild symptoms (a cold, a mild headache, a cough, tiredness) are \"none\". If you are unsure whether it is life-threatening, answer \"medical\". "
    "Answer with one JSON object only: {\"emergency\": \"none\" | \"medical\" | \"self_harm\"}.")
_UNKNOWN_ANSWER = re.compile(r"don'?t know|do not know|not sure|no idea|can'?t say|\bpata nahi|maloom nahi|nahi pata|yaad nahi|نہیں پتا|پتا نہیں|معلوم نہیں|یاد نہیں", re.I)


@dataclass
class Decision:
    mode: str                          # "emergency" | "message" | "medical" | "pass"
    understanding: Understanding
    reply: dict | None = None          # ready-made structured reply for emergency / message (no model call needed)
    note: str | None = None            # system note for the model when mode == "medical"
    intent: str = "other"


def new_context() -> dict:
    return {"symptoms": [], "duration": None, "severity": None, "onset": None, "context": [], "details": None, "pending": None}


def get_context(state: dict) -> dict:
    ctx = state.get(CONTEXT_KEY)
    return ctx if isinstance(ctx, dict) and "symptoms" in ctx else new_context()


def reset(state: dict) -> None:
    """The episode is over (a medical or emergency reply was delivered): the next message starts clean."""
    state.pop(CONTEXT_KEY, None)


def emergency_reply(language: str, kind: str = "medical") -> dict:
    block = EMERGENCY_TEXT["self_harm"] if kind == "self_harm" else EMERGENCY_TEXT
    text = block.get(language, block["english"])
    return {"type": "emergency", "message": text["message"], "emergency": {"level": "emergency", "reason": text["reason"]}}


def message_reply(text: str) -> dict:
    return {"type": "message", "message": text}


def missing_fields(ctx: dict) -> list[str]:
    missing = [name for name in REQUIRED_FIELDS if name != "details" and not ctx.get(name)]
    if settings.MEDICAL_FOLLOWUP_DETAILS and not missing and not ctx.get("details") and not (ctx.get("severity") and len(ctx.get("symptoms") or []) >= 2):
        missing.append("details")
    return missing


def _merge(ctx: dict, u: Understanding) -> None:
    for symptom in u.symptoms:
        if symptom not in ctx["symptoms"]:
            ctx["symptoms"].append(symptom)
    for key in ("duration", "severity", "onset"):
        if getattr(u, key) and not ctx.get(key):
            ctx[key] = getattr(u, key)
    for flag in u.context:
        if flag not in ctx["context"]:
            ctx["context"].append(flag)


def _short(text: str) -> bool:
    return 0 < len(text.split()) <= MAX_ANSWER_WORDS


def _apply_answer(ctx: dict, pending: str, text: str, u: Understanding) -> bool:
    """The patient's reply to the question we asked. True when it was taken as the answer."""
    _merge(ctx, u)
    if pending == "duration":
        if ctx["duration"]:
            return True
        if _UNKNOWN_ANSWER.search(text):
            ctx["duration"] = "unknown"        # an explicit "I don't know" is an answer: never asked again
            return True
        if u.symptoms:
            return False                       # the patient added another symptom, not a duration: keep the symptom, ask about the duration again
        if _short(text):
            ctx["duration"] = text.strip()[:80]    # the patient's own words, kept as written
            return True
        return False
    if pending == "details":
        ctx["details"] = " ".join(text.split())[:200] or "none"     # any reply completes it ("no" included): their own words, nothing guessed
        return True
    if pending == "symptoms":
        if ctx["symptoms"]:
            return True
        if _short(text) and not _UNKNOWN_ANSWER.search(text):
            ctx["symptoms"].append(text.strip()[:80])   # a symptom we do not have a word for: their own words, never replaced by a guess
            return True
        return False
    return False


def context_note(ctx: dict) -> str:
    parts = [f"symptoms: {', '.join(ctx['symptoms'])}"]
    for key in ("duration", "severity", "onset"):
        parts.append(f"{key}: {ctx[key] if ctx.get(key) else 'not stated'}")
    if ctx.get("details"):
        parts.append(f"the patient's answer about severity and other symptoms: \"{ctx['details']}\"")
    if ctx.get("context"):
        parts.append(f"context: {', '.join(ctx['context'])}")
    return ("Information the patient has stated so far (nothing else is known; do not assume or add anything, and ask no question in your reply): " + "; ".join(parts) +
            ". 'unknown' means the patient said they do not know.")


def assess_turn(text: str, language: str, state: dict, understanding=None) -> Decision:
    """Decide how this patient message is handled. Mutates `state[CONTEXT_KEY]`; the caller saves the state.
    `understanding` = the word-list reading already enriched by the model (model_understanding.merge); None = read it here from the word lists."""
    u = understanding or understand(text, language)
    if u.emergency_signals:                        # 1. emergency first, on every message, never delayed by a question
        reset(state)
        return Decision("emergency", u, reply=emergency_reply(language, "self_harm" if "self_harm" in u.emergency_signals else "medical"), intent=u.intent)

    ctx = get_context(state)
    pending = ctx.get("pending")
    answered = False
    if pending and not u.is_ack and u.intent not in ("doctor_search", "record_explanation"):
        answered = _apply_answer(ctx, pending, text, u)
    if not answered and u.intent in SYMPTOM_FLOW_INTENTS:
        _merge(ctx, u)
    elif not answered:
        if pending:
            state[CONTEXT_KEY] = ctx            # the patient went elsewhere (greeting, doctor, record, general question): keep the episode open
        return Decision("pass", u, intent=u.intent)

    missing = missing_fields(ctx)
    if missing:
        field_name = missing[0]                    # one question at a time
        ctx["pending"] = field_name
        state[CONTEXT_KEY] = ctx
        return Decision("message", u, reply=message_reply(question_for(field_name, ctx, language)), intent=u.intent)
    ctx["pending"] = None
    state[CONTEXT_KEY] = ctx
    return Decision("medical", u, note=context_note(ctx), intent=u.intent)


def enforce(reply: dict, decision: Decision, language: str, state: dict) -> dict | None:
    """Check the model's validated reply against the gate. Returns a replacement structured reply, or None to accept it.
    - A medical reply that says "emergency" becomes the emergency response (no doctor cards).
    - A medical reply for a message the gate did not clear (vague, or an unrecognised complaint) is replaced by the next clarification question."""
    if reply.get("type") != "medical":
        return None
    if (reply.get("emergency") or {}).get("level") == "emergency":
        reset(state)
        return emergency_reply(language)
    if decision.mode == "medical" or decision.intent in ("general_medical_question", "doctor_search", "record_explanation"):
        return None
    ctx = get_context(state)
    field_name = (missing_fields(ctx) or ["symptoms"])[0]
    ctx["pending"] = field_name
    state[CONTEXT_KEY] = ctx
    return message_reply(question_for(field_name, ctx, language))


# ------------------------------------------------------------------ second emergency layer (model, one short call)
CHECKED_INTENTS = ("symptom_report", "diagnosis_request", "vague_medical", "other")      # not: doctor_search, record_explanation, general_medical_question, emergency_signal


def needs_model_check(decision: Decision, text: str) -> bool:
    """A message the word list did not flag, that is not a greeting / doctor / record / general question, and is long enough to carry a complaint."""
    u = decision.understanding
    return (settings.MEDICAL_EMERGENCY_MODEL_CHECK and decision.mode != "emergency" and not u.is_ack and u.intent in CHECKED_INTENTS and len(text.strip()) >= 8)


async def model_emergency_kind(chat, text: str, **model_options) -> str | None:
    """\"medical\" | \"self_harm\" | None. One short call with ONLY this message (no history, no records). Any failure or unreadable answer -> None (logged without the text)."""
    try:
        result = await asyncio.wait_for(chat([{"role": "system", "content": EMERGENCY_CHECK_PROMPT}, {"role": "user", "content": text.strip()[:600]}], max_tokens=200, json_mode=True, **model_options), 15)   # 30 tokens could be used up by a reasoning model's hidden thinking before any answer
        raw = (result["text"] or "").strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        value = json.loads(raw).get("emergency")
        return value if value in ("medical", "self_harm") else None
    except Exception as exc:                      # includes the browser leaving: the caller's own checks handle that
        logger.warning("emergency_model_check_failed type=%s", type(exc).__name__)
        return None


async def assess_turn_checked(text: str, language: str, state: dict, chat, model_text: str | None = None, **model_options) -> Decision:
    """`assess_turn` plus the model. With MEDICAL_MODEL_UNDERSTANDING (default) the model reads the meaning of every message the word list
    did not flag, in any Urdu / Roman Urdu spelling: an emergency it finds replaces the decision and clears the episode, and the symptoms,
    duration and intent it found are added to the word-list reading. Without it, only the older yes / no emergency check runs. Any model
    failure leaves the word-list decision unchanged."""
    if settings.MEDICAL_MODEL_UNDERSTANDING:
        u = understand(text, language)
        if not u.emergency_signals and not u.is_ack and len(text.strip()) >= 8:      # a word-list emergency is final: no model call
            info = await model_understanding.read_message(chat, model_text or text, **model_options)     # a long message: its condensed version (the word lists above read all of it)
            if info and info["emergency"]:
                reset(state)
                logger.info("model_understanding flagged kind=%s", info["emergency"])
                return Decision("emergency", u, reply=emergency_reply(language, info["emergency"]), intent="emergency_signal")
            if info:
                u = model_understanding.merge(u, info)
        return assess_turn(text, language, state, understanding=u)
    decision = assess_turn(text, language, state)
    if needs_model_check(decision, text):
        kind = await model_emergency_kind(chat, text, **model_options)
        if kind:
            reset(state)
            logger.info("emergency_model_check flagged kind=%s", kind)
            return Decision("emergency", decision.understanding, reply=emergency_reply(language, kind), intent="emergency_signal")
    return decision
