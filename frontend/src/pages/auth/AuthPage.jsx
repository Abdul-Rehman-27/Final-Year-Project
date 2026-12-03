import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";

import AuthTabs from "../../components/auth/AuthTabs.jsx";
import LoginForm from "../../components/auth/LoginForm.jsx";
import RegisterForm from "../../components/auth/RegisterForm.jsx";
import RoleSelector from "../../components/auth/RoleSelector.jsx";
import Logo from "../../components/common/Logo.jsx";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { dashboardPath } from "../../utils/errors.js";

const FEATURES = [
  { key: "assistant", icon: <><path d="M21 12a8 8 0 0 1-11.5 7.2L4 20l1-4.5A8 8 0 1 1 21 12z" /><path d="M8 12h.01M12 12h.01M16 12h.01" /></> },
  { key: "booking", icon: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M8 3v4M16 3v4M3 10h18M9 15l2 2 4-4" /></> },
  { key: "records", icon: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M9 13h6M9 17h4" /></> },
  { key: "queue", icon: <><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3" /><path d="M7 12h10" /></> },
];

/** What the app does: four clear feature rows on a frosted card. */
function FeatureList({ t }) {
  return (
    <ul className="mt-10 grid max-w-xl gap-3 sm:grid-cols-2">
      {FEATURES.map(({ key, icon }, i) => (
        <li
          key={key}
          style={{ animationDelay: `${150 + i * 90}ms` }}
          className="group flex animate-fade-up items-start gap-3 rounded-2xl border border-white/25 bg-white/[0.14] p-4 shadow-lg shadow-black/10 backdrop-blur-md transition-all duration-300 hover:-translate-y-1 hover:bg-white/[0.22]"
        >
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white text-brand-700 shadow-md transition-transform duration-300 group-hover:rotate-6 group-hover:scale-105">
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icon}</svg>
          </span>
          <span className="min-w-0">
            <span className="block font-bold text-white">{t(`auth.features.${key}.title`)}</span>
            <span className="mt-0.5 block text-sm leading-snug text-white/80">{t(`auth.features.${key}.text`)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Screen 1 - Login and Register. `mode` comes from the route (/login or /register). */
export default function AuthPage({ mode }) {
  const { t } = useLanguage();
  const { isAuthenticated, user } = useAuth();
  const navigate = useNavigate();
  const [role, setRole] = useState("patient");

  const canRegister = role === "patient";

  // Only patients can register: if a staff role is picked on /register, go to /login
  useEffect(() => {
    if (mode === "register" && !canRegister) navigate("/login", { replace: true });
  }, [mode, canRegister, navigate]);

  if (isAuthenticated && user) return <Navigate to={dashboardPath(user.role)} replace />;

  const isRegister = mode === "register";

  return (
    <div className="grid min-h-screen bg-surface lg:grid-cols-[1.05fr_1fr]">
      {/* Left: brand panel (hidden on small screens) */}
      <aside className="relative hidden overflow-hidden bg-brand-gradient p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div aria-hidden="true" className="dot-grid absolute inset-0 opacity-60" />
        <div aria-hidden="true" className="absolute -start-24 -top-24 h-80 w-80 animate-float rounded-full bg-brand-200/30 blur-3xl" />
        <div aria-hidden="true" className="absolute -bottom-32 -end-20 h-96 w-96 animate-float-slow rounded-full bg-emerald-300/25 blur-3xl" />

        <div className="relative"><Logo name={t("brand")} tagline={t("brandTagline")} light /></div>

        <div key={mode} className="relative animate-fade-up">
          <h1 className="max-w-lg text-5xl font-black leading-tight">
            {t(isRegister ? "auth.welcome.registerTitle" : "auth.welcome.title")}
          </h1>
          <p className="mt-4 max-w-md text-lg text-white/85">
            {t(isRegister ? "auth.welcome.registerSubtitle" : "auth.welcome.subtitle")}
          </p>
          <FeatureList t={t} />
        </div>

        <p className="relative text-sm text-white/75">{t("brandFooter")}</p>
      </aside>

      {/* Right: form */}
      <main className="relative flex flex-col overflow-hidden px-6 py-6 sm:px-12">
        <div aria-hidden="true" className="pointer-events-none absolute -end-32 -top-32 h-80 w-80 rounded-full bg-brand-100/60 blur-3xl" />

        <div className="relative lg:hidden">
          <Logo name={t("brand")} tagline={t("brandTagline")} />
        </div>

        <div className="relative mx-auto flex w-full max-w-md flex-1 flex-col justify-center py-8">
          <div className="animate-scale-in space-y-6 rounded-3xl border border-line/70 bg-white/90 p-6 shadow-lift backdrop-blur sm:p-8">
            <RoleSelector value={role} onChange={setRole} />
            <AuthTabs
              mode={mode}
              showRegister={canRegister}
              onChange={(next) => navigate(next === "register" ? "/register" : "/login")}
            />
            <div key={mode} className="animate-fade-up">
              {isRegister ? <RegisterForm /> : <LoginForm role={role} />}
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
