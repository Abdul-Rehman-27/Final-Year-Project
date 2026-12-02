import { callLine } from "../lib/emergency";

// Mode C (plan): an emergency response. A clearly distinct red notice, never a medical card, never doctor cards, never a question.
// The text comes from the server; the numbers are added here from the app's own constants (the hospital number comes from the portal contact).
const EMERGENCY_TITLE = { english: "EMERGENCY - seek care now", urdu: "ایمرجنسی - فوراً طبی مدد لیں", roman: "EMERGENCY - foran madad lein" };

const withLtrNumbers = (text) => String(text).split(/([+\d][\d\s()-]{2,}\d)/).map((part, index) => (index % 2 === 1 ? <bdi key={index} dir="ltr">{part}</bdi> : part));

export default function EmergencyNotice({ message, reason, language = "english", contact = null }) {
  const lang = EMERGENCY_TITLE[language] ? language : "english";
  const rtl = lang === "urdu";
  return (
    <div role="alert" dir={rtl ? "rtl" : "ltr"} className={`w-full rounded-2xl border-2 border-red-400 bg-red-50 p-5 text-red-950 ${rtl ? "text-right font-urdu leading-9" : "text-left"}`}>
      <p className="flex items-center gap-2 text-[17px] font-extrabold"><span aria-hidden="true">🚨</span>{EMERGENCY_TITLE[lang]}</p>
      {reason && <p className="mt-2 text-[16px] font-semibold leading-6">{reason}</p>}
      {message && <p className="mt-2 whitespace-pre-wrap break-words text-[16px] leading-6">{message}</p>}
      <p className="mt-3 rounded-xl bg-red-100 px-4 py-3 text-[16px] font-bold leading-6">{withLtrNumbers(callLine(lang, contact?.hospitalNumber || ""))}</p>
    </div>
  );
}
