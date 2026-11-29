"""Doctor recommendation: the two-call pipeline for "which doctor should I see?".

Call 1 (small model call): detect the likely condition and specialty from the patient's own messages.
Retrieval: search the knowledge base with the condition NAME (not the raw symptoms) to get the specialty that treats it.
Doctors and slots then come from the live hospital database, never from the model or the knowledge base.
Every step has a fallback, so a model outage still gives a sensible answer from the knowledge base alone.
"""
import json
import re

from app.rag.retrieve import departments, retrieve

CONFIDENT = 0.3
GENERAL = "General Medicine"

# "which doctor do you recommend", "kis doctor ko dikhaun", ... but NOT questions about free times or booking.
RECOMMEND_RE = re.compile(
    r"recommend|suggest(?!ion)|which doctor|what doctor|which specialist|what specialist|who should i (see|consult|visit)|should i (see|visit|consult)|"
    r"best doctor|right doctor|right specialist|kaun\s*s?[ai]? doctor|kon\s*s?[ai]? doctor|kis doctor|konsa doctor|kaunsa doctor|"
    r"کون سا ڈاکٹر|کون سی ڈاکٹر|کس ڈاکٹر|کونسا ڈاکٹر|ڈاکٹر.{0,12}(تجویز|بتائ)",
    re.IGNORECASE,
)
NOT_RECOMMEND_RE = re.compile(r"\b\d{1,2}[:.]\d{2}\b|\b(free|slot|slots|available|availability|book|booking|appointment|cancel|reschedule)\b|اپائنٹمنٹ|دستیاب", re.IGNORECASE)

TEXT = {
    "english": {
        "intro": "Based on what you described, a {specialty} specialist is the best fit. This is guidance, not a diagnosis.",
        "urgent": " If your symptoms are severe or getting worse, seek emergency care now instead of waiting for an appointment.",
        "fallback": "We have no {specialty} doctor available right now. These doctors are available:",
        "none": "I couldn't find any doctor with free slots right now. Please contact the hospital front desk.",
        "ask": "Tell me what symptoms you have (for example fever, chest pain, skin rash) and I'll suggest the right specialist.",
    },
    "urdu": {
        "intro": "آپ کی بتائی ہوئی علامات کے مطابق {specialty} کا ماہر سب سے مناسب رہے گا۔ یہ رہنمائی ہے، تشخیص نہیں۔",
        "urgent": " اگر علامات شدید ہوں یا بڑھ رہی ہوں تو اپائنٹمنٹ کا انتظار نہ کریں، فوراً ایمرجنسی میں جائیں۔",
        "fallback": "اس وقت {specialty} کا کوئی ڈاکٹر دستیاب نہیں۔ یہ ڈاکٹر دستیاب ہیں:",
        "none": "فی الحال کسی ڈاکٹر کا کوئی وقت خالی نہیں۔ براہِ کرم ہسپتال کے استقبالیہ سے رابطہ کریں۔",
        "ask": "مجھے اپنی علامات بتائیں (مثلاً بخار، سینے میں درد، جلد پر دانے) تاکہ میں مناسب ماہر تجویز کر سکوں۔",
    },
    "roman": {
        "intro": "Aap ki batayi hui alamaat ke mutabiq {specialty} ka mahir sab se munasib rahega. Yeh rehnumai hai, tashkhees nahi.",
        "urgent": " Agar alamaat shadeed hon ya barh rahi hon to appointment ka intezar na karein, foran emergency mein jayen.",
        "fallback": "Is waqt {specialty} ka koi doctor available nahi. Yeh doctors available hain:",
        "none": "Filhal kisi doctor ka koi waqt khali nahi. Barah-e-karam hospital ke front desk se rabta karein.",
        "ask": "Mujhe apni alamaat batayen (maslan bukhar, seene mein dard, jild par daane) taake main munasib specialist bata sakoon.",
    },
}


def is_recommendation_request(text: str) -> bool:
    return bool(RECOMMEND_RE.search(text)) and not NOT_RECOMMEND_RE.search(text)


def symptom_context(history: list[dict], current: str) -> str:
    """The patient's own recent messages (not the assistant's), so 'for this' refers to what they already described."""
    user_lines = [item["content"] for item in history if item["role"] == "user"][-6:]
    if current and (not user_lines or user_lines[-1] != current):
        user_lines.append(current)
    # The recommend question itself carries no symptoms, so it is dropped when something earlier exists.
    symptoms = [line for line in user_lines if not is_recommendation_request(line)] or user_lines
    return " . ".join(symptoms)[-800:]


def has_symptom_content(text: str) -> bool:
    return bool(text.strip()) and bool(retrieve(text, 1)) and retrieve(text, 1)[0]["score"] >= CONFIDENT


CALL1_PROMPT = (
    "You are a clinical triage helper that only chooses the right hospital specialty. From the patient's messages, answer with ONE JSON object only: "
    "{{\"condition\": \"most likely standard clinical term in English, or unknown\", \"specialty\": \"one of: {specialties}\"}}. "
    "Do not diagnose or give advice. If the symptoms are unclear, use condition \"unknown\" and specialty \"{general}\"."
)


async def detect_condition(text: str, chat, model_options: dict) -> dict | None:
    """API call 1. Returns {condition, specialty} or None on any model problem."""
    prompt = CALL1_PROMPT.format(specialties=", ".join(departments()), general=GENERAL)
    try:
        result = await chat([{"role": "system", "content": prompt}, {"role": "user", "content": text[:1000]}], max_tokens=120, json_mode=True, **model_options)
        raw = (result["text"] or "").strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(raw)
        return {"condition": str(data.get("condition") or "").strip(), "specialty": str(data.get("specialty") or "").strip()}
    except Exception:
        return None


async def recommend_specialty(text: str, chat, model_options: dict) -> dict:
    """{specialty, condition, urgency, source}: model condition -> knowledge base, then raw text -> knowledge base, then the model's own specialty."""
    call1 = await detect_condition(text, chat, model_options)
    condition = (call1 or {}).get("condition", "")
    if condition and condition.lower() != "unknown":
        hits = retrieve(condition, 1)
        if hits and hits[0]["score"] >= CONFIDENT:
            entry = hits[0]["entry"]
            return {"specialty": entry["specialty"], "condition": condition, "urgency": entry["urgency"], "source": "rag"}
    hits = retrieve(text, 1)
    if hits and hits[0]["score"] >= CONFIDENT:
        entry = hits[0]["entry"]
        return {"specialty": entry["specialty"], "condition": entry["condition"], "urgency": entry["urgency"], "source": "rules"}
    specialty = (call1 or {}).get("specialty", "")
    known = {name.lower(): name for name in departments()}
    if specialty.lower() in known:
        return {"specialty": known[specialty.lower()], "condition": condition, "urgency": "routine", "source": "llm"}
    return {"specialty": GENERAL, "condition": "", "urgency": "routine", "source": "default"}


def doctors_for(specialty: str, doctors: list[dict]) -> list[dict]:
    words = departments().get(specialty, [specialty.lower()]) + [specialty.lower()]
    matched = []
    for doctor in doctors:
        source = f"{doctor.get('department', '')} {doctor.get('specialty', '')}".lower()
        if any(word in source for word in words):
            matched.append(doctor)
    return matched
