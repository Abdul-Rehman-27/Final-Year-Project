import { callLine } from "./lib/emergency";

const LABELS = {
  english: {
    symptoms: "Symptoms",
    condition: "Condition",
    causes: "Possible causes",
    notDiagnosis: "Possibilities only, not a diagnosis.",
    why: "Why",
    specialty: "Recommended specialist",
    specialtyNote: "Book with a doctor from this department below.",
    specialtyNone: "No doctor from this department has free times in the app right now. Please ask the hospital reception.",
    tips: "Quick tips",
    source: "Source",
    noEvidence: "No trusted source matched this, so no possible causes are shown. A doctor should assess it.",
    emergency: "Emergency check",
    levels: ["EMERGENCY - seek care now", "See a doctor soon", "Not an emergency right now"],
  },
  urdu: {
    symptoms: "علامات",
    condition: "حالت",
    causes: "ممکنہ وجوہات",
    notDiagnosis: "یہ صرف امکانات ہیں، تشخیص نہیں۔",
    why: "وجہ",
    specialty: "تجویز کردہ ماہر ڈاکٹر",
    specialtyNote: "نیچے اس شعبے کے ڈاکٹر سے وقت لیں۔",
    specialtyNone: "اس وقت ایپ میں اس شعبے کا کوئی ڈاکٹر دستیاب نہیں۔ براہِ کرم ہسپتال کے استقبالیہ سے پوچھیں۔",
    tips: "فوری مشورے",
    source: "ماخذ",
    noEvidence: "کوئی معتبر ماخذ نہیں ملا، اس لیے ممکنہ وجوہات نہیں دکھائی گئیں۔ ڈاکٹر سے معائنہ کروائیں۔",
    emergency: "ایمرجنسی کی جانچ",
    levels: ["ایمرجنسی - فوراً طبی مدد لیں", "جلد ڈاکٹر کو دکھائیں", "فی الحال ایمرجنسی نہیں"],
  },
  roman: {
    symptoms: "Alamaat",
    condition: "Halat",
    causes: "Mumkin wajohaat",
    notDiagnosis: "Yeh sirf imkaanaat hain, tashkhees nahi.",
    why: "Wajah",
    specialty: "Tajweez karda specialist",
    specialtyNote: "Neeche is shobay ke doctor se waqt lein.",
    specialtyNone: "Is waqt app mein is shobay ka koi doctor available nahi. Barah-e-karam hospital reception se poochein.",
    tips: "Fori mashwaray",
    source: "Madkhaz",
    noEvidence: "Koi mustanad madkhaz nahi mila, is liye mumkin wajohaat nahi dikhayi gayin. Doctor se check karwayen.",
    emergency: "Emergency check",
    levels: ["EMERGENCY - foran madad lein", "Jald doctor ko dikhayen", "Filhal emergency nahi"],
  },
};

const EMERGENCY_STYLES = {
  emergency: "border-red-300 bg-red-100 text-red-950",
  see_doctor_soon: "border-amber-300 bg-amber-100 text-amber-950",
  not_emergency: "border-emerald-300 bg-emerald-100 text-emerald-950",
};

// Numbers stay left-to-right even inside Urdu text.
function withLtrNumbers(text) {
  return String(text).split(/([+\d][\d\s()-]{2,}\d)/).map((part, index) => (index % 2 === 1 ? <bdi key={index} dir="ltr">{part}</bdi> : part));
}

// A cause is a plain name. Older saved replies hold {name, percent}: only the name is shown, the percentage is never drawn (plan phase 5/8: no disease probabilities).
const causeName = (item) => String(item && typeof item === "object" ? item.name || "" : item || "");

const BANNER_STYLES = {
  emergency: "bg-red-100 text-red-900",
  see_doctor_soon: "bg-amber-100 text-amber-900",
  not_emergency: "bg-emerald-50 text-emerald-900",
};

// Embedded design: one coloured banner (level + reason + who to call), then the cause bars.
function Banner({ emergency, labels, levelIndex, contact, language }) {
  const callText = emergency.level === "not_emergency" ? "" : callLine(language, contact?.hospitalNumber || "");
  return (
    <div className={`rounded-xl px-5 py-4 text-[16px] font-bold leading-6 ${BANNER_STYLES[emergency.level]}`}>
      <p>{labels.levels[levelIndex]}{emergency.reason ? <>. <HighlightedText text={emergency.reason} /></> : null}</p>
      {callText && <p className="mt-1">{withLtrNumbers(callText)}</p>}
    </div>
  );
}

// The server's "why" for each cause: the patient's own symptoms that point to it (cause_evidence = [{name, why}]).
const whyFor = (evidence, name) => (Array.isArray(evidence) ? evidence.find((item) => item && item.name === name)?.why || "" : "");

function CauseList({ title, note, items, evidence, whyLabel }) {
  const causes = (Array.isArray(items) ? items : []).map(causeName).filter(Boolean);
  if (!causes.length) return null;
  return (
    <section>
      <h4 className="mb-2 text-[12px] font-bold uppercase tracking-[0.8px] text-ink-soft">{title}</h4>
      <ul className="space-y-2 text-[16px] leading-6 text-ink">
        {causes.map((name, index) => {
          const why = whyFor(evidence, name);
          return (
            <li key={index} className="flex gap-2">
              <span aria-hidden="true" className="shrink-0 text-brand-700">{index + 1}.</span>
              <span>
                <span className="font-semibold"><HighlightedText text={name} /></span>
                {why && <span className="block text-[14px] leading-5 text-ink-soft">{whyLabel}: <HighlightedText text={why} /></span>}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="mt-2 text-[12px] text-ink-soft">{note}</p>
    </section>
  );
}

function HighlightedText({ text }) {
  return String(text).split("**").map((part, index) => (
    index % 2 === 1
      ? <strong key={index} className="font-semibold text-[#173a34]">{part}</strong>
      : part
  ));
}

function Specialty({ data, labels, compact = false }) {
  if (!data.recommended_specialty) return null;
  const hasDoctors = Array.isArray(data.doctors) && data.doctors.length > 0;
  return compact
    ? <section><h4 className="mb-0.5 text-[10px] font-bold text-brand-800">{labels.specialty}</h4><p className="text-[11px] leading-4">{data.recommended_specialty}</p></section>
    : (
      <section className="rounded-xl border border-line px-4 py-3">
        <h4 className="text-[12px] font-bold uppercase tracking-[0.8px] text-ink-soft">{labels.specialty}</h4>
        <p className="text-[16px] font-semibold leading-6 text-brand-800">{data.recommended_specialty}</p>
        <p className="text-[12px] text-ink-soft">{hasDoctors ? labels.specialtyNote : labels.specialtyNone}</p>
      </section>
    );
}

function ItemList({ title, items, tip = false, evidence = null, whyLabel = "" }) {
  if (!Array.isArray(items) || !items.some(Boolean)) return null;
  return (
    <section>
      <h4 className="mb-1 text-[10px] font-bold text-brand-800">{title}</h4>
      <ul className="space-y-0.5 text-[11px] leading-4 text-[#34514b]">
        {items.filter(Boolean).map((item, index) => (
          <li key={index} className="flex gap-1.5">
            <span aria-hidden="true" className="shrink-0 text-brand-700">{tip ? "✓" : "•"}</span>
            <span>
              <HighlightedText text={typeof item === "object" ? causeName(item) : item} />
              {evidence && whyFor(evidence, causeName(item)) && <span className="block text-[10px] text-ink-muted">{whyLabel}: <HighlightedText text={whyFor(evidence, causeName(item))} /></span>}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// Larger list used by the embedded design.
function BareList({ title, items, tip = false }) {
  if (!Array.isArray(items) || !items.some(Boolean)) return null;
  return (
    <section>
      <h4 className="mb-2 text-[12px] font-bold uppercase tracking-[0.8px] text-ink-soft">{title}</h4>
      <ul className="space-y-1 text-[16px] leading-6 text-ink">
        {items.filter(Boolean).map((item, index) => (
          <li key={index} className="flex gap-2"><span aria-hidden="true" className="shrink-0 text-brand-700">{tip ? "✓" : "•"}</span><span><HighlightedText text={item} /></span></li>
        ))}
      </ul>
    </section>
  );
}

// Sources come from the server (built from the MedlinePlus chunks the lookup returned), never from the model. Only a plain https link is drawn as a link.
const safeUrl = (url) => (/^https:\/\/[^\s]+$/.test(String(url || "")) ? url : "");

function Sources({ data, labels }) {
  const sources = (Array.isArray(data.sources) ? data.sources : []).filter((item) => item && item.title);
  if (!sources.length && data.evidence !== "none") return null;
  if (!sources.length) return <p className="text-[12px] text-ink-soft">{labels.noEvidence}</p>;
  return (
    <p className="text-[12px] text-ink-soft">
      {labels.source}: {sources.map((item, index) => (
        <span key={index}>{index ? " · " : ""}{safeUrl(item.url) ? <a href={safeUrl(item.url)} target="_blank" rel="noopener noreferrer" className="underline">{item.title}</a> : item.title}{item.source ? ` (${item.source})` : ""}</span>
      ))}
    </p>
  );
}

// The medical assessment only (type "medical"). `bare` drops the outer card (the embedded chat draws its own).
// A follow-up question is never part of this component (plan phase 8): it is an ordinary assistant message.
export default function StructuredReply({ data, language = "english", bare = false, contact = null }) {
  if (!data || data.type !== "medical") return null;
  const selectedLanguage = LABELS[language] ? language : "english";
  const labels = LABELS[selectedLanguage];
  const emergency = data.emergency || {};
  const levels = { emergency: 0, see_doctor_soon: 1, not_emergency: 2 };
  const levelIndex = levels[emergency.level];
  const direction = selectedLanguage === "urdu";

  if (bare) {
    return (
      <div dir={direction ? "rtl" : "ltr"} className={`w-full space-y-5 text-ink ${direction ? "text-right font-urdu leading-9" : "text-left"}`}>
        {levelIndex !== undefined && <Banner emergency={emergency} labels={labels} levelIndex={levelIndex} contact={contact} language={selectedLanguage} />}
        <CauseList title={labels.causes} note={labels.notDiagnosis} items={data.possible_causes} evidence={data.cause_evidence} whyLabel={labels.why} />
        {data.condition && <p className="text-[16px] leading-6"><HighlightedText text={data.condition} /></p>}
        <BareList title={labels.symptoms} items={data.symptoms} />
        <BareList title={labels.tips} items={data.quick_tips} tip />
        <Specialty data={data} labels={labels} />
        <Sources data={data} labels={labels} />
      </div>
    );
  }

  return (
    <div dir={direction ? "rtl" : "ltr"} className={`w-full space-y-2.5 ${bare ? "" : "rounded-xl border border-[#dce9e5] bg-[#f3f8f6] p-3"} text-[#24413c] ${direction ? "text-right" : "text-left"} ${direction ? "font-serif" : ""}`} style={direction ? { fontFamily: "'Noto Nastaliq Urdu', 'Noto Naskh Arabic', serif" } : undefined}>
      {levelIndex !== undefined && (
        <div className={`w-full rounded-lg border px-3 py-2 ${EMERGENCY_STYLES[emergency.level]}`}>
          <p className="mb-1 text-[9px] font-semibold uppercase tracking-wide opacity-80">{labels.emergency}</p>
          <div className="flex items-center gap-2 text-[11px] font-bold">
            <span aria-hidden="true">{levelIndex === 0 ? "🚨" : levelIndex === 1 ? "⚠️" : "✓"}</span>
            <span>{labels.levels[levelIndex]}</span>
          </div>
          {emergency.reason && <p className="mt-1 text-[10px] leading-4"><HighlightedText text={emergency.reason} /></p>}
        </div>
      )}
      <ItemList title={labels.symptoms} items={data.symptoms} />
      {data.condition && <section><h4 className="mb-0.5 text-[10px] font-bold text-brand-800">{labels.condition}</h4><p className="text-[11px] leading-4"><HighlightedText text={data.condition} /></p></section>}
      <ItemList title={labels.causes} items={data.possible_causes} evidence={data.cause_evidence} whyLabel={labels.why} />
      <ItemList title={labels.tips} items={data.quick_tips} tip />
      <Specialty data={data} labels={labels} compact />
      <Sources data={data} labels={labels} />
    </div>
  );
}
