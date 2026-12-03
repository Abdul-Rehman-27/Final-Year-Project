import { useLanguage } from "../../context/LanguageContext.jsx";

const OPTIONS = [
  { code: "en", label: "EN" },
  { code: "ur", label: "اردو" },
];

/** EN | اردو pill toggle with a sliding highlight. */
export default function LanguageSwitch() {
  const { lang, setLang } = useLanguage();
  const activeIndex = Math.max(0, OPTIONS.findIndex((o) => o.code === lang));
  return (
    <div className="relative inline-grid grid-cols-2 rounded-full border border-line bg-white p-0.5 shadow-sm" dir="ltr">
      <span
        aria-hidden="true"
        className="absolute inset-y-0.5 start-0.5 w-[calc(50%-2px)] rounded-full bg-brand-gradient shadow-glow transition-transform duration-300 ease-out"
        style={{ transform: `translateX(${activeIndex * 100}%)` }}
      />
      {OPTIONS.map((o) => (
        <button
          key={o.code}
          type="button"
          onClick={() => setLang(o.code)}
          aria-pressed={lang === o.code}
          className={`relative z-10 min-w-[3.25rem] rounded-full px-3 py-1 text-sm font-bold transition-colors duration-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 ${
            lang === o.code ? "text-white" : "text-ink-muted hover:text-brand-700"
          } ${o.code === "ur" ? "font-urdu" : ""}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
