import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import Logo from "../common/Logo.jsx";
import Avatar from "../common/Avatar.jsx";
import { NAV_ICONS } from "./navIcons.jsx";

const LogoutIcon = () => (
  <svg aria-hidden="true" viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M10 17l5-5-5-5M15 12H3" />
    <path d="M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6" />
  </svg>
);

/** Logo + navigation links + logout. `items` = [{ to, labelKey, end? }]. */
export default function Sidebar({ items, onNavigate, portalLabel, userCard }) {
  const { t } = useLanguage();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const onLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <nav className="flex h-full flex-col p-5" aria-label="Main">
      <div className="mb-8 px-2">
        <Logo name={t("brand")} tagline={t("brandTagline")} />
        {portalLabel && (
          <p className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-brand-tint px-2.5 py-1 text-[11px] font-bold uppercase tracking-[.1em] text-brand-700">
            <span aria-hidden="true" className="h-1.5 w-1.5 animate-pulse-ring rounded-full bg-brand-600" />
            {portalLabel}
          </p>
        )}
      </div>

      <ul className="stagger min-h-0 flex-1 space-y-1.5 overflow-y-auto pe-1">
        {items.map((item) => (
          <li key={item.to}>
            <NavLink
              to={item.to}
              end={item.end}
              onClick={onNavigate}
              className={({ isActive }) => {
                const active = isActive || item.matchPaths?.some((path) => location.pathname.startsWith(path));
                return `group relative flex items-center gap-3 overflow-hidden rounded-xl px-4 py-3 ${item.icon ? "text-base" : "text-lg"} font-bold transition-all duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 ${
                  active
                    ? "bg-brand-gradient text-white shadow-glow"
                    : "text-ink-muted hover:bg-brand-50 hover:text-brand-700"
                }`;
              }}
            >
              {item.icon && (
                <span className="transition-transform duration-200 group-hover:scale-110 group-active:scale-95">
                  {NAV_ICONS[item.icon]}
                </span>
              )}
              <span className="transition-transform duration-200 group-hover:translate-x-0.5 rtl:group-hover:-translate-x-0.5">
                {t(item.labelKey)}
              </span>
            </NavLink>
          </li>
        ))}
      </ul>

      {userCard ? (
        <div className="mt-3 flex shrink-0 items-center gap-3 rounded-2xl border border-line/70 bg-brand-soft p-3">
          <Avatar name={userCard.name} size="sm" />
          <div className="min-w-0 flex-1">
            <p className="truncate font-bold">{userCard.name}</p>
            <p className="truncate text-sm text-ink-muted">{userCard.subtitle}</p>
          </div>
          <button
            onClick={onLogout}
            aria-label={t("dashboards.logout")}
            title={t("dashboards.logout")}
            className="rounded-xl bg-white p-2 text-ink-muted shadow-sm transition-all hover:bg-red-50 hover:text-red-600 active:scale-95"
          >
            <LogoutIcon />
          </button>
        </div>
      ) : (
        <button
          onClick={onLogout}
          className="mt-2 flex shrink-0 items-center gap-3 rounded-xl px-4 py-3 text-start font-bold text-ink-muted transition-colors hover:bg-red-50 hover:text-red-600"
        >
          <LogoutIcon />
          {t("dashboards.logout")}
        </button>
      )}
    </nav>
  );
}
