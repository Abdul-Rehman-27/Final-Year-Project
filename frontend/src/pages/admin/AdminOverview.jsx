import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import Alert from "../../components/common/Alert.jsx";
import StaffSection from "../../components/admin/StaffSection.jsx";
import StatCard from "../../components/common/StatCard.jsx";
import { NAV_ICONS } from "../../components/layout/navIcons.jsx";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { adminOverviewService } from "../../services/adminOverviewService.js";
import useStaff from "../../hooks/useStaff.js";

const QUICK_ACTIONS = [
  { to: "/admin/staff", labelKey: "admin.nav.staff", icon: "staff" },
  { to: "/admin/departments", labelKey: "admin.nav.departments", icon: "departments" },
  { to: "/admin/roles", labelKey: "admin.nav.roles", icon: "roles" },
  { to: "/admin/knowledge-base", labelKey: "admin.nav.knowledgeBase", icon: "knowledge" },
  { to: "/admin/evaluation", labelKey: "admin.nav.evaluation", icon: "evaluation" },
  { to: "/admin/audit-logs", labelKey: "admin.nav.auditLogs", icon: "audit" },
];

const STAT_ICONS = {
  doctors: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 3v6a6 6 0 0 0 12 0V3" /><path d="M12 15v2a4 4 0 0 0 8 0v-3" /><circle cx="20" cy="12" r="2" /></svg>,
  patients: NAV_ICONS.patients,
  staff: NAV_ICONS.staff,
  today: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M19 8v6M22 11h-6" /></svg>,
};

const greetingKey = (hour) => (hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening");

/** Screen 9 - Admin Dashboard: welcome banner, totals, quick actions and the latest staff accounts. */
export default function AdminOverview() {
  const { t } = useLanguage();
  const { user } = useAuth();
  const staffApi = useStaff();
  const [stats, setStats] = useState({ doctors: 0, patients: 0, staff: 0, today: 0 });
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    adminOverviewService.getStats().then((value) => {
      if (active) setStats(value);
    }).catch(() => {
      if (active) setError(t("admin.overviewLoadError"));
    });
    return () => { active = false; };
  }, [t]);

  const now = new Date();
  const firstName = (user?.full_name || "").split(" ")[0];
  const today = now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

  return (
    <>
      {/* Welcome banner */}
      <section className="relative mb-6 overflow-hidden rounded-3xl bg-brand-gradient p-6 text-white shadow-lift sm:p-8">
        <div aria-hidden="true" className="dot-grid absolute inset-0 opacity-50" />
        <div aria-hidden="true" className="absolute -end-16 -top-20 h-64 w-64 animate-float rounded-full bg-white/10 blur-2xl" />
        <div aria-hidden="true" className="absolute -bottom-24 end-40 h-56 w-56 animate-float-slow rounded-full bg-emerald-300/20 blur-2xl" />
        <div className="relative flex flex-wrap items-end justify-between gap-6">
          <div className="min-w-0">
            <p className="text-sm font-bold uppercase tracking-[.12em] text-white/70">{today}</p>
            <h1 className="mt-2 text-3xl font-black tracking-tight sm:text-4xl">
              {t(`admin.home.greeting.${greetingKey(now.getHours())}`)}{firstName ? `, ${firstName}` : ""}
            </h1>
            <p className="mt-2 max-w-xl text-white/85">{t("admin.home.intro")}</p>
          </div>
          <span className="inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/15 px-4 py-2 text-sm font-bold backdrop-blur">
            <span aria-hidden="true" className="h-2 w-2 animate-pulse-ring rounded-full bg-emerald-300" />
            {t("admin.administrator")}
          </span>
        </div>
      </section>

      {error && <div className="mb-5"><Alert>{error}</Alert></div>}

      <div className="stagger mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard value={stats.doctors} label={t("admin.stats.doctors")} icon={STAT_ICONS.doctors} />
        <StatCard value={stats.patients} label={t("admin.stats.patients")} icon={STAT_ICONS.patients} />
        <StatCard value={stats.staff} label={t("admin.stats.staff")} icon={STAT_ICONS.staff} />
        <StatCard value={stats.today} label={t("admin.stats.today")} icon={STAT_ICONS.today} />
      </div>

      {/* Quick actions */}
      <section className="mb-6">
        <div className="mb-3">
          <h2 className="text-xl font-black">{t("admin.home.quickTitle")}</h2>
          <p className="text-sm text-ink-muted">{t("admin.home.quickHint")}</p>
        </div>
        <div className="stagger grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
          {QUICK_ACTIONS.map((action) => (
            <Link
              key={action.to}
              to={action.to}
              className="group relative flex flex-col items-start gap-3 overflow-hidden rounded-2xl border border-line/80 bg-white p-4 shadow-soft transition-all duration-300 hover:-translate-y-1 hover:border-transparent hover:shadow-lift focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600"
            >
              <span aria-hidden="true" className="absolute inset-0 bg-brand-gradient opacity-0 transition-opacity duration-300 group-hover:opacity-100" />
              <span className="relative flex h-11 w-11 items-center justify-center rounded-xl bg-brand-tint text-brand-700 transition-all duration-300 group-hover:rotate-6 group-hover:bg-white/20 group-hover:text-white">
                {NAV_ICONS[action.icon]}
              </span>
              <span className="relative font-bold transition-colors duration-300 group-hover:text-white">{t(action.labelKey)}</span>
              <span className="relative -mt-1 flex items-center gap-1 text-xs font-bold text-ink-muted transition-colors duration-300 group-hover:text-white/80">
                {t("admin.home.open")}
                <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 transition-transform duration-300 group-hover:translate-x-1" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
              </span>
            </Link>
          ))}
        </div>
      </section>

      <StaffSection {...staffApi} limit={5} />
    </>
  );
}
