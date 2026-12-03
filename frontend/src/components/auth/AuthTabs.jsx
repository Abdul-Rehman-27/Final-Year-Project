import { useLanguage } from "../../context/LanguageContext.jsx";

/**
 * Log in | Register underline tabs.
 * Only patients can register, so the Register tab is not rendered for doctor/admin.
 */
export default function AuthTabs({ mode, onChange, showRegister }) {
  const { t } = useLanguage();
  const tabs = showRegister ? ["login", "register"] : ["login"];
  return (
    <div role="tablist" className="flex gap-8 border-b border-line">
      {tabs.map((id) => {
        const active = mode === id;
        return (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(id)}
            className={`group relative pb-3 text-lg font-bold transition-colors focus:outline-none focus-visible:text-brand-700
              ${active ? "text-brand-700" : "text-ink-muted hover:text-brand-700"}`}
          >
            {t(`auth.tabs.${id}`)}
            <span
              aria-hidden="true"
              className={`absolute inset-x-0 -bottom-px h-[3px] rounded-full bg-brand-gradient transition-transform duration-300 ${
                active ? "scale-x-100" : "scale-x-0 group-hover:scale-x-50"
              }`}
            />
          </button>
        );
      })}
    </div>
  );
}
