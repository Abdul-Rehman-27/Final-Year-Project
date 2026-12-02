"""Phase 1 (plan: CityHospital Medical Assistant Implementation Plan): multilingual query understanding.

Input: one patient message. Output: `Understanding` - language, intent, and ONLY what the patient explicitly wrote
(symptoms, duration, severity, onset, context, emergency signals). Rules:
- English, Urdu script and Roman Urdu are supported. Spelling variants are normalised for MATCHING only; the patient's words are never rewritten.
- Unknown stays unknown: a field the patient did not state is None / empty. Nothing is guessed or inferred.
- Pure rules (no model call): free, instant, testable. Words outside the lists below are simply not recognised, never guessed
  (medical_safety.py then asks the patient instead of assuming).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

INTENTS = (
    "emergency_signal", "symptom_report", "diagnosis_request", "general_medical_question",
    "vague_medical", "record_explanation", "doctor_search", "other",
)
# Intents that must pass through the clarification / emergency gate (medical_safety.py) before any medical card.
SYMPTOM_FLOW_INTENTS = ("symptom_report", "diagnosis_request", "vague_medical")


@dataclass
class Understanding:
    language: str                      # "english" | "urdu" | "roman"
    intent: str
    symptoms: list[str] = field(default_factory=list)          # canonical English names of symptoms the patient wrote
    duration: str | None = None        # the patient's own words, e.g. "2 din se"; None = not stated
    severity: str | None = None        # "mild" | "moderate" | "severe" | None
    onset: str | None = None           # "sudden" | "gradual" | None
    context: list[str] = field(default_factory=list)           # explicit flags only: child, baby, pregnant, diabetes, blood_pressure, asthma
    emergency_signals: list[str] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)            # disease words for general questions (as the patient wrote them)
    normalized: str = ""
    is_ack: bool = False               # a bare greeting / thanks / ok


# ------------------------------------------------------------------ normalisation (for matching only)
_ROMAN_VARIANTS = {
    "bimari": "bemari", "beemari": "bemari", "bimaari": "bemari", "bemaari": "bemari",
    "mujhy": "mujhe", "mujhay": "mujhe", "mjhe": "mujhe", "mjhy": "mujhe", "mujhey": "mujhe",
    "bukhaar": "bukhar", "bokhar": "bukhar", "bukhr": "bukhar",
    "khaansi": "khansi", "khansee": "khansi", "zukaam": "zukam", "nazla": "zukam", "nazlah": "zukam",
    "ultiyan": "ulti", "ultiya": "ulti", "uli": "ulti", "pet": "pait", "gale": "gala", "seene": "seena", "sene": "seena", "sina": "seena",
    "sardard": "sar dard", "sirdard": "sar dard", "sir": "sir",
    "chakar": "chakkar", "chakkr": "chakkar", "kamzoori": "kamzori", "thakawat": "thakan", "thakaan": "thakan",
    "haftay": "hafta", "hafte": "hafta", "haftey": "hafta", "hafton": "hafta", "ghantay": "ghanta", "ghante": "ghanta", "ghanton": "ghanta", "ghantey": "ghanta",
    "dino": "din", "dinon": "din", "mahine": "mahina", "mahinay": "mahina", "mahinon": "mahina", "mahiney": "mahina", "sal": "saal",
    "tabiat": "tabiyat", "tabyat": "tabiyat", "bohat": "bahut", "buhat": "bahut", "bhut": "bahut", "bohot": "bahut", "bahot": "bahut",
    "shaded": "shadeed", "shadid": "shadeed", "achanak": "achanak", "achanuk": "achanak", "ekdum": "achanak",
    "dast": "dast", "qay": "ulti", "qai": "ulti", "kamar": "kamar", "kaan": "kaan", "dant": "daant", "dard": "dard", "drd": "dard",
    "jaan": "jaan", "saans": "saans", "sans": "saans", "sanse": "saans", "pyaas": "pyas", "khujli": "khujli", "kharish": "kharish",
}
_AR_MAP = str.maketrans({"ي": "ی", "ك": "ک", "ه": "ہ", "ۃ": "ہ", "ى": "ی", "ئ": "ئ", "أ": "ا", "إ": "ا", "آ": "آ"})
_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed]")


def normalize(text: str) -> str:
    """Lower-case, unify Urdu letter variants, drop diacritics, and map common Roman Urdu spellings to one form. For matching only."""
    text = unicodedata.normalize("NFKC", text or "").lower().replace("’", "'")
    text = _DIACRITICS.sub("", text).translate(_AR_MAP)
    tokens = re.split(r"(\s+|[^\w\u0600-\u06ff']+)", text)
    return "".join(_ROMAN_VARIANTS.get(token, token) if re.fullmatch(r"[a-z']+", token or "") else token for token in tokens)


# ------------------------------------------------------------------ symptom lexicon (canonical name, regex on normalised text)
_IN = r"(?:mein|me|main|ma|men)"
_SYMPTOMS: list[tuple[str, str]] = [
    ("headache", rf"head ?ache|head pain|head (?:hurts?|is (?:hurting|pounding))|migraine|\bsar (?:{_IN} )?dard|\bsar dard|سر (?:میں )?درد|سردرد"),
    ("fever", r"fever|high temperature|\bbukhar|بخار"),
    ("cough", r"cough|\bkhansi|کھانسی|کھانس"),
    ("sore throat", rf"sore throat|throat (?:pain|ache|hurts?|is sore)|\bgala (?:{_IN} )?dard|\bgala kharab|گلے (?:میں )?درد|گلا (?:خراب|درد)"),
    ("runny nose or cold", r"runny nose|blocked nose|stuffy nose|\bcold\b|\bflu\b|sneez|\bzukam|زکام|نزلہ|چھینک"),
    ("stomach pain", rf"stomach ?(?:pain|ache)|abdominal pain|belly pain|tummy (?:pain|ache|hurts)|pain in (?:my )?(?:stomach|abdomen)|(?:stomach|belly|tummy) (?:hurts?|is hurting|aches?)|\bpait (?:{_IN} )?dard|\bpait dard|\bpait kharab|پیٹ (?:میں )?درد|پیٹ درد|پیٹ خراب"),
    ("nausea or vomiting", r"vomit|nausea|nauseous|throwing up|\bulti|\bmatli|الٹی|متلی|\bقے\b"),
    ("diarrhoea", r"diarrh|loose (?:motion|stool)s?|\bdast\b|\bpatla pakhana|دست"),
    ("chest pain", rf"chest (?:pain|tightness|pressure|discomfort)|pain in (?:my )?chest|\bseena (?:{_IN} )?(?:dard|bhari|jakran)|\bseena dard|سینے (?:میں )?(?:درد|جکڑن|دباؤ)|سینہ درد"),
    ("shortness of breath", rf"short(?:ness)? of breath|breathless|difficulty (?:in )?breathing|trouble breathing|hard to breathe|can'?t breathe|cannot breathe|\bsaans (?:\w+ ){{0,3}}(?:takleef|taklif|mushkil|mushkel|dushwari|duswari|dushwar|duswar|dikkat|diqqat|problem|phool|ruk)|\bsaans phool|\bsaans (?:nahi|na) (?:aa|a|le)|\bsaans (?:ukhar|ukhad)|gasping|gasp for|not breathing|stopped breathing|stops breathing|turning blue|blue lips|choking|struggling to breathe|unable to breathe|سانس (?:\S+ ){{0,3}}(?:تکلیف|مشکل|دشواری|دقت|پھول|رک|اکھڑ)|سانس نہیں|سانس رک|دم گھٹ"),
    ("dizziness", r"dizz|vertigo|light-?headed|\bchakkar|چکر"),
    ("weakness or tiredness", r"weakness|\bweak\b|fatigue|tired(?:ness)?|exhaust|\bkamzori|\bthakan|کمزوری|تھکن|تھکاوٹ"),
    ("back pain", rf"back ?(?:pain|ache)|back (?:hurts?|is hurting)|\bkamar (?:{_IN} )?dard|\bkamar dard|کمر (?:میں )?درد"),
    ("joint pain", rf"joint (?:pain|ache)|(?:knee|shoulder|elbow|wrist|ankle|hip)s? (?:pain|hurts?|aches?|is hurting)|\bghutn\w* (?:{_IN} )?dard|گھٹنے (?:میں )?درد|\bjod\w* (?:{_IN} )?dard|جوڑوں (?:میں )?درد"),
    ("body ache", rf"body ?(?:ache|pain)s?|muscle (?:pain|ache)|\b(?:jism|badan) (?:{_IN} )?dard|جسم (?:میں )?درد|بدن (?:میں )?درد"),
    ("ear pain", rf"ear ?(?:ache|pain)|ear (?:hurts?|is hurting)|pain in (?:my )?ear|\bkaan (?:{_IN} )?dard|\bkaan dard|کان (?:میں )?درد"),
    ("eye problem", rf"eye (?:pain|ache|redness|irritation)|red eyes?|blurr(?:y|ed) vision|\baankh(?:on|en)? (?:{_IN} )?(?:dard|lal|jalan)|آنکھ(?:وں)? (?:میں )?(?:درد|جلن)|دھندلا"),
    ("toothache", rf"tooth ?(?:ache|pain)|tooth hurts|teeth hurt|\bdaant (?:{_IN} )?dard|\bdaant dard|دانت (?:میں )?درد|دانت درد"),
    ("rash or itching", r"\brash\b|\bitch|\bkharish|\bkhujli|خارش|دانے"),
    ("thirst or frequent urination", r"thirst|frequent urination|urinat\w+ (?:a lot|often)|\bpyas\b|\bbar bar peshab|پیاس|بار بار پیشاب"),
    ("burning urine", rf"burning (?:urine|urination|when (?:i )?(?:pee|urinat\w+))|\bpeshab (?:{_IN} )?jalan|پیشاب (?:میں )?جلن"),
    ("loss of appetite", r"(?:no|loss of|lost) appetite|\bbhook (?:nahi|kam)|بھوک (?:نہیں|کم)"),
    ("constipation", r"constipat|\bqabz|قبض"),
    ("swelling", r"swell|swollen|\bsojan|\bsoojan|سوجن"),
    ("acidity", r"acidity|heartburn|burning (?:feeling |sensation )?in (?:my )?stomach|\bgas\b|acid reflux|تیزابیت|گیس"),
]
_SYMPTOM_RX = [(name, re.compile(pattern, re.I)) for name, pattern in _SYMPTOMS]
CANONICAL_SYMPTOMS = frozenset(name for name, _ in _SYMPTOMS)     # the English names that may be embedded for a non-English patient (phase 4)

# ------------------------------------------------------------------ emergency lexicon: the danger signs listed in the existing reply prompt (REPLY_SYSTEM_PROMPT), no more.
# Negation ("no chest pain") is NOT handled on purpose: a wrongly raised alarm is safe, a missed emergency is not (plan phase 9: emergency sensitivity).
_EMERGENCY: list[tuple[str, str]] = [
    ("chest_pain", rf"chest (?:pain|tightness|pressure|discomfort)|chest (?:hurts?|aches?|is tight|feels tight)|chest (?:feels? )?(?:very |so |really )?(?:heavy|crushed)|crushing (?:pain|chest)|(?:band|weight|squeez\w*|elephant) (?:around|on|in|across) (?:my |the )?chest|heavy(?:ness)? (?:in |on )?(?:my |the )?chest|(?:pain|pressure|tightness|discomfort) (?:in|on) (?:my |the )?chest|heart attack|\bseena (?:{_IN} )?(?:\w+ ){{0,2}}(?:dard|bhari|jakran)|\bseena dard|\bseena (?:par|pe) (?:\w+ ){{0,2}}(?:wazan|bojh|dard)|dil ka daura|سینے (?:میں )?(?:\S+ )?(?:درد|جکڑن|دباؤ|بھاری)|سینے پر (?:\S+ )?(?:\S+ )?(?:وزن|بوجھ|درد)|سینہ درد|دل کا دورہ"),
    ("breathing", rf"short(?:ness)? of breath|breathless|difficulty (?:in )?breathing|trouble breathing|hard to breathe|can'?t breathe|cannot breathe|\bsaans (?:\w+ ){{0,3}}(?:takleef|taklif|mushkil|mushkel|dushwari|duswari|dushwar|duswar|dikkat|diqqat|problem|phool|ruk)|\bsaans phool|\bsaans (?:nahi|na) (?:aa|a|le)|\bsaans (?:ukhar|ukhad)|gasping|gasp for|not breathing|stopped breathing|stops breathing|turning blue|blue lips|choking|struggling to breathe|unable to breathe|سانس (?:\S+ ){{0,3}}(?:تکلیف|مشکل|دشواری|دقت|پھول|رک|اکھڑ)|سانس نہیں|سانس رک|دم گھٹ"),
    ("fainting", r"faint|pass(?:ed|ing)? out|black(?:ed|ing)? out|unconscious|not conscious|unresponsive|not responding|(?:not|won'?t|isn'?t|can'?t) (?:wake|waking|be woken)|collaps|\bbehosh|\bbe-?hosh|\bhosh (?:kho|nahi)|بے ہوش|ہوش (?:کھو|نہیں)|\bغش"),
    ("severe_bleeding", r"(?:severe|heavy|profuse|uncontrol\w+) bleeding|bleeding (?:heavily|a lot|badly|won'?t stop|will not stop)|vomit\w* blood|cough\w* (?:up )?blood|blood in (?:my )?(?:vomit|stool)|\bkhoon (?:bahut|zyada|nahi ruk|band nahi|ki ulti|ruk nahi)|\bkhansi (?:mein |me )?khoon|\bulti (?:mein |me )?khoon|کھانسی میں خون|منہ سے خون|شدید خون|خون (?:بہت|زیادہ|بند نہیں|رک نہیں)|خون کی الٹی"),
    ("stroke_signs", r"face (?:is )?droop|drooping face|mouth (?:is )?(?:droop|hanging)|(?:can'?t|cannot|unable to) (?:lift|raise|move) (?:his|her|my|the) (?:arm|leg)|slurred speech|garbled|(?:suddenly|sudden) (?:can'?t|cannot|unable to) (?:see|speak|talk)|lost (?:his |her |my )?vision|(?:can'?t|cannot|unable to) speak|(?:weakness|numbness) (?:on|in) (?:one|the left|the right) (?:side|arm|leg)|one[- ]sided weakness|\bchehra (?:tedha|latak)|\bzub?aan (?:lad|lar)|\bbolne (?:mein|me|main) (?:takleef|mushkil)|منہ (?:ٹیڑھا|ٹیڑھ)|چہرہ (?:ٹیڑھا|لٹک)|زبان (?:لڑکھڑا|بند)|آدھے جسم"),
    ("confusion", r"confus\w+|disorient\w+|\bhosh (?:mein|me|main) nahi|ہوش میں نہیں|ذہنی الجھن"),
    ("seizure", r"seizure|convuls|(?:having|had|has|got|keeps? having) (?:a |some )?fits?\b|\bmirgi|\bdaura (?:pad|par)|\bdaure (?:pad|par)|مرگی|دورہ پڑ|دورے پڑ"),
    ("baby_fever", r"(?:baby|infant|newborn|nawzaid\w*|\d+ ?(?:months?|mahina) ?(?:old|ka|ki|ke)|نومولود|چھوٹا بچہ).{0,40}(?:fever|temperature|bukhar|بخار)|(?:fever|temperature|bukhar|بخار).{0,40}(?:baby|infant|newborn|nawzaid\w*|\d+ ?(?:months?|mahina) ?(?:old|ka|ki|ke)|نومولود|چھوٹا بچہ)"),
    ("cannot_keep_fluids", r"(?:can'?t|cannot|unable to|not able to|won'?t) (?:keep|hold)(?: any)? (?:water|fluids?|food|anything) down|vomiting everything|vomit\w* (?:everything|whatever|all)|throw\w* up (?:everything|whatever)|\bpani (?:bhi )?(?:nahi|na) (?:ruk|tik)|\bhar cheez (?:ki )?ulti|پانی (?:بھی )?(?:نہیں )?(?:رک|ٹک)|سب کچھ (?:کی )?الٹی"),
]
_EMERGENCY += [
    # Self-harm: its own response text (medical_safety.EMERGENCY_TEXT["self_harm"]). Wording is a draft: needs clinician / native-speaker review.
    ("self_harm", r"kill (?:my ?self|me)\b|end (?:my|this) life|take my own life|want(?:ed)? to die|wanna die|suicid\w*|(?:don'?t|do not) want to (?:live|be alive)|better off dead|(?:hurt|harm) myself|self[- ]?harm|ending it all|"
                 r"\bkhud ?kushi|\bapni jaan (?:le|de)|\bjaan dena chah|\bmarna chah|\bmar jana chah|\bjeena nahi chah|\bzindagi khatam|"
                 r"خودکشی|جان (?:دینا|دے دوں)|مرنا چاہ|جینا نہیں چاہ|زندگی ختم"),
    # "I am about to die": the general emergency text
    ("dying", r"(?:going|about) to die|i(?:'m| am) dying|feel like (?:i am |i'm )?dying|\bmarne wal[ae i]+\b|\bmar jaunga|\bmar jaungi|\bmar raha hoon|\bmar rahi hoon|مر جاؤں گ|مرنے والا|مرنے والی|مر رہا ہوں|مر رہی ہوں"),
]
_EMERGENCY_RX = [(code, re.compile(pattern, re.I)) for code, pattern in _EMERGENCY]

# ------------------------------------------------------------------ duration, severity, onset, context
_NUMBER_WORDS = (r"\d+|one|two|three|four|five|six|seven|eight|nine|ten|a|an|couple of|few|several|"
                 r"ek|aik|do|teen|char|panch|paanch|chhe|che|saat|aath|nau|das|کچھ|ایک|دو|تین|چار|پانچ|چھ|سات|آٹھ|نو|دس")
_UNITS = r"minutes?|mins?|minat|hours?|hrs?|ghanta|days?|din|weeks?|hafta|months?|mahina|years?|saal|منٹ|گھنٹ\w*|دن|ہفت\w*|مہین\w*|سال"
_ANCHORS = (r"yesterday|today|this morning|last night|tonight|morning|last week|the day before yesterday|"
            r"kal raat|kal|aaj subah|aaj|subah|raat|parson|pichle hafta|pichle hafte|"
            r"کل رات|کل|آج صبح|آج|صبح|رات|پرسوں|پچھلے ہفتے")
_DURATION_RX = [
    re.compile(rf"(?<![\w\u0600-\u06ff])(?:for|since|from|past|last|pichle|پچھلے)?\s*(?:{_NUMBER_WORDS})\s+(?:{_UNITS})(?:\s+(?:ago|se|سے))?(?![\w\u0600-\u06ff])", re.I),
    re.compile(rf"(?<![\w\u0600-\u06ff])(?:since|from)\s+(?:{_ANCHORS})(?![\w\u0600-\u06ff])", re.I),
    re.compile(rf"(?<![\w\u0600-\u06ff])(?:{_ANCHORS})\s+(?:se|سے)(?![\w\u0600-\u06ff])", re.I),
    re.compile(r"(?<![\w\u0600-\u06ff])(?:started|began|began on|since)(?:\s+\w+)?\s+(?:yesterday|today|this morning|last night)(?![\w\u0600-\u06ff])", re.I),
]
_SEVERITY = [
    ("severe", re.compile(r"severe|unbearable|extreme|terrible|worst|intense|very (?:bad|painful)|\bshadeed|\bbahut (?:tez|zyada|sakht)|\bbardasht se bahar|شدید|بہت (?:تیز|زیادہ|سخت)|برداشت سے باہر", re.I)),
    ("moderate", re.compile(r"moderate|medium|\bdarmiyana|درمیانہ", re.I)),
    ("mild", re.compile(r"\bmild|slight|a (?:little|bit)|\bhalka|\bhalki|\bthora|\bthori|ہلکا|ہلکی|تھوڑا|تھوڑی", re.I)),
]
_ONSET = [
    ("sudden", re.compile(r"sudden|all of a sudden|\bachanak|اچانک", re.I)),
    ("gradual", re.compile(r"gradual|slowly|\baahista|\bdheere|آہستہ|دھیرے", re.I)),
]
_CONTEXT = [
    ("baby", re.compile(r"\bbaby\b|infant|newborn|نومولود", re.I)),
    ("child", re.compile(r"\bchild\b|\bkid\b|\bson\b|\bdaughter\b|\bbeta\b|\bbeti\b|\bbach(?:a|i|e|ay|ey|on)\b|\bbachch(?:a|i|e|ay|ey|on)\b|بچہ|بچی|بیٹا|بیٹی", re.I)),
    ("pregnant", re.compile(r"pregnan|\bhamila\b|\bhamal\b|حاملہ|حمل", re.I)),
    ("diabetes", re.compile(r"diabet|\bsugar (?:patient|ka|ki)\b|ذیابیطس|شوگر", re.I)),
    ("blood_pressure", re.compile(r"blood pressure|hypertension|\bbp\b|بلڈ پریشر", re.I)),
    ("asthma", re.compile(r"asthma|\bdama\b|دمہ", re.I)),
]

# ------------------------------------------------------------------ intent helpers
_ACK = re.compile(r"^\s*(?:hi+|hello|hey|hye|salam|salaam|assalam\w*(?: o alaikum| alaikum)?|aoa|thanks|thank you|thx|ok|okay|ji|shukriya|shukria|jazak\w*|شکریہ|سلام|السلام علیکم|اچھا|ٹھیک ہے|جی)[\s!.,،]*$", re.I)
_VAGUE = re.compile(r"\bbemari|\btabiyat|\billness|\bsick\b|\bunwell|not feeling well|not well|\bdisease|health problem|بیماری|طبیعت|صحت", re.I)
_GENERAL_Q = re.compile(r"\bwhat (?:is|are|causes)\b|causes of|symptoms of|signs of|how (?:to|do|can) (?:i |we )?(?:prevent|treat|cure)|tell me about|\bexplain\b|information (?:on|about)|\bbatain\b|\bbatao\b|\bbataiye\b|\bbatayen\b|kya hai|kya hota|\bwajah|baare mein|baray (?:mein|me|main|ma)|bare (?:mein|me|main|ma)|کیا ہے|کیا ہوتا|بارے میں|بتائیں|بتاؤ|وجوہات", re.I)
_FIRST_PERSON = re.compile(r"\b(?:i|i'm|i've|my|me|mine)\b|\b(?:mujhe|mera|meri|mere|hamara|hamari)\b|مجھے|میرا|میری|میرے|ہمارا", re.I)
_DIAGNOSIS = re.compile(r"what (?:do i have|is wrong with me|disease|illness)|which (?:disease|illness)|diagnos\w*|kya bemari|kaun si bemari|mujhe kya hua|مجھے کیا ہوا|کون سی بیماری|تشخیص", re.I)
_DISEASE = re.compile(r"\b(?:diabetes|sugar|hypertension|blood pressure|asthma|malaria|dengue|typhoid|covid|corona|cancer|tuberculosis|tb|anemia|anaemia|hepatitis|pneumonia|arthritis|thyroid|cholesterol|kidney|stroke|allerg\w*|infection|ulcer|jaundice|migraine|bp)\b|ذیابیطس|شوگر|بلڈ پریشر|دمہ|ملیریا|ڈینگی|ٹائیفائیڈ|کینسر|ٹی بی|ہیپاٹائٹس|نمونیا|گٹھیا|تھائیرائیڈ|کولیسٹرول|گردے|یرقان|انفیکشن", re.I)
_RECORD = re.compile(r"\b(?:lab|labs|report|reports|prescription|prescriptions|test results?|blood test|x-?ray|mri|scan|reference range|allerg\w*|nuskha|nuskhe|dawai|dawa|medicine|medication|tablets?|syrup)\b|رپورٹ|نسخہ|دوا|ٹیسٹ|الرجی", re.I)
_DOCTOR = re.compile(r"\b(?:doctors?|dr\.?|specialists?|physician|appointments?|book(?:ing)?|slots?|cardiolog\w*|dermatolog\w*|neurolog\w*|orthop\w*|pediatric\w*|paediatric\w*|gynae?c\w*|ent|dentist|hospital|address|timings?|opening hours|visiting hours|phone number)\b|ڈاکٹر|اپائنٹمنٹ|ہسپتال", re.I)


def _find_all(text: str, table) -> list[str]:
    return [name for name, rx in table if rx.search(text)]


def extract_symptoms(text: str) -> list[str]:
    return _find_all(normalize(text), _SYMPTOM_RX)


def emergency_signals(text: str) -> list[str]:
    return _find_all(normalize(text), _EMERGENCY_RX)


def extract_duration(text: str) -> str | None:
    """The patient's own words for how long, or None. Never a guess."""
    norm = normalize(text)
    for rx in _DURATION_RX:
        found = rx.search(norm)
        if found:
            return " ".join(found.group(0).split())
    return None


def _first(table, text: str) -> str | None:
    return next((name for name, rx in table if rx.search(text)), None)


def understand(text: str, language: str | None = None) -> Understanding:
    """Understand one message. `language` is the already-detected language ("english" | "urdu" | "roman"); None = detect here."""
    if language is None:
        from app.api import language_of   # lazy: api imports this module
        language = language_of(text)
    norm = normalize(text)
    symptoms = _find_all(norm, _SYMPTOM_RX)
    signals = _find_all(norm, _EMERGENCY_RX)
    u = Understanding(language=language, intent="other", symptoms=symptoms, duration=extract_duration(text),
                      severity=_first(_SEVERITY, norm), onset=_first(_ONSET, norm), context=_find_all(norm, _CONTEXT),
                      emergency_signals=signals, normalized=norm, is_ack=bool(_ACK.match(norm)))
    u.topics = sorted({m.group(0) for m in _DISEASE.finditer(norm)})
    if signals:
        u.intent = "emergency_signal"
    elif u.is_ack:
        u.intent = "other"
    elif _RECORD.search(norm) and not symptoms:
        u.intent = "record_explanation"
    elif _DOCTOR.search(norm) and not symptoms:
        u.intent = "doctor_search"
    elif _DIAGNOSIS.search(norm):
        u.intent = "diagnosis_request"
    elif symptoms:
        asks_general = bool(_GENERAL_Q.search(norm)) and not _FIRST_PERSON.search(norm) and u.duration is None
        u.intent = "general_medical_question" if asks_general else "symptom_report"
    elif u.topics:
        u.intent = "general_medical_question"
    elif _VAGUE.search(norm):
        u.intent = "vague_medical"
    return u
