import { useLanguage } from "../../context/LanguageContext.jsx";

const ROLES = ["patient", "doctor", "receptionist", "admin"];

const ROLE_ICONS = {
  patient: <><circle cx="12" cy="7" r="4" /><path d="M20 21a8 8 0 0 0-16 0" /></>,
  doctor: <><path d="M6 3v6a6 6 0 0 0 12 0V3" /><path d="M12 15v2a4 4 0 0 0 8 0v-3" /><circle cx="20" cy="12" r="2" /></>,
  receptionist: <><rect x="3" y="4" width="18" height="12" rx="2" /><path d="M8 20h8M12 16v4M7 9h4M7 12h7" /></>,
  admin: <><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z" /><path d="m9 12 2 2 4-4" /></>,
};

/** "I am a  [Patient | Doctor | Receptionist | Admin]" segmented control with icons. */
export default function RoleSelector({ value, onChange }) {
  const { t } = useLanguage();
  return (
    <div>
      <p id="role-label" className="mb-2 text-sm font-bold">
        {t("auth.iAm")}
      </p>
      <div role="radiogroup" aria-labelledby="role-label" className="grid grid-cols-4 gap-1.5 rounded-2xl border border-line bg-surface p-1.5">
        {ROLES.map((role) => {
          const active = value === role;
          return (
            <button
              key={role}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onChange(role)}
              className={`group flex flex-col items-center gap-1 rounded-xl px-1 py-2.5 text-xs font-bold transition-all duration-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 sm:text-sm
                ${active ? "bg-brand-gradient text-white shadow-glow" : "text-ink-muted hover:-translate-y-0.5 hover:bg-white hover:text-brand-700 hover:shadow-soft"}`}
            >
              <svg viewBox="0 0 24 24" className={`h-5 w-5 transition-transform duration-300 ${active ? "scale-110" : "group-hover:scale-110"}`} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                {ROLE_ICONS[role]}
              </svg>
              <span className="truncate">{t(`auth.roles.${role}`)}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
