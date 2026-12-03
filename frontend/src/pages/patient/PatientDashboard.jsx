import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { useAsync } from "../../hooks/useAsync.js";
import { patientPortalService } from "../../services/patientPortalService.js";
import { dashboardView } from "../../utils/patientAdapters.js";
import LoadState from "../../components/patient/LoadState.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Chip from "../../components/patient/Chip.jsx";
import MicroLabel from "../../components/patient/MicroLabel.jsx";
import PatientPageHeader from "../../components/patient/PatientPageHeader.jsx";
import PortalBadge from "../../components/patient/PortalBadge.jsx";
import PortalButton from "../../components/patient/PortalButton.jsx";
import PortalCard from "../../components/patient/PortalCard.jsx";

const replace = (text, values) => Object.entries(values).reduce((r, [k, v]) => r.replace(`{${k}}`, v), text);
const badgeTone = { Confirmed: "success", Pending: "warning", Completed: "neutral", Ready: "success", Scheduled: "warning" };
const statusKey = { Confirmed: "confirmed", Pending: "pending", Completed: "completed", Ready: "ready", Scheduled: "scheduled" };

function todayText() {
  const today = new Date();
  const weekday = new Intl.DateTimeFormat("en-US", { weekday: "long" }).format(today);
  const day = new Intl.DateTimeFormat("en-US", { day: "numeric" }).format(today);
  const month = new Intl.DateTimeFormat("en-US", { month: "long" }).format(today);
  return `${weekday}, ${day} ${month}`;
}

export default function PatientDashboard() {
  const { t, lang } = useLanguage();
  const { data, error, loading, reload } = useAsync(() => patientPortalService.getDashboard(), []);
  const view = data ? dashboardView(data, lang) : null;
  return <LoadState loading={loading} error={error} onRetry={reload} hasData={!!view}>{view && <DashboardBody view={view} />}</LoadState>;
}

function DashboardBody({ view }) {
  const { t } = useLanguage();
  const { user } = useAuth();
  const navigate = useNavigate();
  const fullName = (user?.full_name || view.patientName || "").trim();
  const firstName = fullName.split(/\s+/)[0];
  const hour = new Date().getHours();
  const greeting = hour < 12 ? t("patient.greetings.morning") : hour < 18 ? t("patient.greetings.afternoon") : t("patient.greetings.evening");
  const nextAppointment = view.next;
  const { stats } = view;
  const goToAssistant = (event) => { event.preventDefault(); navigate("/patient/assistant"); };
  const tokenText = nextAppointment ? t("patient.viewToken").replace("{token}", nextAppointment.token || "") : "";
  const emergencyNote = t("patient.emergencyNote").replace("{number}", view.hospital.emergency);

  const STAT_ICON = {
    rx: <path d="M8 3h6a4 4 0 0 1 0 8H8zM8 3v18M12 11l6 10" />,
    lab: <path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3" />,
    wait: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  };

  return (
    <>
      <PatientPageHeader title={`${greeting}, ${firstName}`} subtitle={`${todayText()} · ${t("patient.attention")}`} />

      <div className="stagger grid gap-[18px] lg:grid-cols-[1.5fr_1fr]">
        <section className="relative overflow-hidden rounded-[22px] bg-brand-gradient p-[26px] text-white shadow-lift">
          <div aria-hidden="true" className="dot-grid absolute inset-0 opacity-50" />
          <div aria-hidden="true" className="absolute -end-16 -top-16 h-56 w-56 animate-float rounded-full bg-white/10 blur-2xl" />
          <div aria-hidden="true" className="absolute -bottom-20 end-24 h-48 w-48 animate-float-slow rounded-full bg-emerald-300/20 blur-2xl" />
          <div className="relative">
            <MicroLabel className="inline-flex items-center gap-2 !text-white/80"><span aria-hidden="true" className="h-2 w-2 animate-pulse-ring rounded-full bg-emerald-300" />{t("patient.nextAppointment")}</MicroLabel>
            {nextAppointment ? <>
            <div className="mt-3 flex flex-wrap items-center gap-4">
              <span aria-hidden="true" className="flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-2xl bg-white text-brand-deep shadow-lg">
                <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M8 3v4M16 3v4M3 10h18M8 14h2M14 14h2M8 17h2" /></svg>
              </span>
              <div className="min-w-0">
                <h2 className="text-[28px] font-bold leading-tight tracking-[-0.5px]">{nextAppointment.date} · {nextAppointment.time}</h2>
                <p className="mt-1 text-[15px] text-white/85">{nextAppointment.doctor} · {nextAppointment.department}{nextAppointment.room ? ` · ${nextAppointment.room}` : ""}</p>
              </div>
            </div>
            <div className="mt-[22px] flex flex-wrap gap-3"><PortalButton as={Link} to={`/patient/print/token?id=${nextAppointment.id}`} target="_blank" rel="noreferrer" variant="onTealLight">{tokenText}</PortalButton><PortalButton as={Link} to="/patient/appointments" variant="onTealOutline">{t("patient.reschedule")}</PortalButton></div></> : <>
            <h2 className="mb-1 mt-3 text-[24px] font-bold tracking-[-0.5px]">{t("patient.noNextAppointment")}</h2>
            <div className="mt-[22px] flex flex-wrap gap-3"><PortalButton as={Link} to="/patient/appointments" variant="onTealLight">{t("patient.bookNow")}</PortalButton></div></>}
          </div>
        </section>
        <PortalCard className="relative overflow-hidden">
          <span aria-hidden="true" className="absolute -end-10 -top-10 h-32 w-32 rounded-full bg-brand-soft" />
          <div className="relative">
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-tint text-brand-700"><svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.5 7.2L4 20l1-4.5A8 8 0 1 1 21 12z" /><path d="M8 12h.01M12 12h.01M16 12h.01" /></svg></span>
              <MicroLabel>{t("patient.notFeelingWell")}</MicroLabel>
            </div>
            <h3 className="mb-3 mt-3 text-[16px] font-bold">{t("patient.describeSymptoms")}</h3>
            <form onSubmit={goToAssistant} className="group/form relative">
              <input aria-label={t("patient.describeSymptoms")} placeholder={t("patient.symptomPlaceholder")} className="h-[48px] w-full rounded-xl border border-field bg-white pe-12 ps-3.5 text-[15px] text-ink shadow-sm outline-none transition-all hover:border-brand-600/40 focus:border-brand-700 focus:shadow-[0_0_0_4px_rgba(15,118,110,0.12)]" />
              <button type="submit" aria-label={t("patient.nav.assistant")} className="absolute end-1.5 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg bg-brand-gradient text-white shadow-glow transition-transform hover:scale-105 active:scale-95"><svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg></button>
            </form>
            <div className="mt-3 flex flex-wrap gap-2.5"><Chip onClick={() => navigate("/patient/assistant")}>{t("patient.symptoms.chestPressure")}</Chip><Chip onClick={() => navigate("/patient/assistant")}>{t("patient.symptoms.fever")}</Chip><Chip onClick={() => navigate("/patient/assistant")}>{t("patient.symptoms.bookDoctor")}</Chip></div>
          </div>
        </PortalCard>
      </div>

      <div className="stagger my-[18px] grid gap-[18px] lg:grid-cols-3">
        <StatCard to="/patient/prescriptions" icon={STAT_ICON.rx} label={t("patient.stats.prescriptions")} number={stats.prescriptions} detail={stats.medicines.length ? replace(t("patient.stats.prescriptionDetail"), { medicines: stats.medicines.join(", ") }) : t("patient.stats.prescriptionNone")} />
        <StatCard to="/patient/lab-reports" icon={STAT_ICON.lab} label={t("patient.stats.results")} number={stats.ready} detail={stats.readyNames.length ? replace(t("patient.stats.resultsDetail"), { names: stats.readyNames.join(", ") }) : t("patient.stats.resultsNone")} />
        <StatCard to="/patient/appointments" icon={STAT_ICON.wait} label={t("patient.stats.awaiting")} number={stats.awaiting} detail={stats.nextAwaiting ? replace(t("patient.stats.awaitingDetail"), { doctor: stats.nextAwaiting.doctor, date: stats.nextAwaiting.date }) : t("patient.stats.awaitingNone")} />
      </div>

      <div className="stagger grid gap-[18px] lg:grid-cols-2">
        <PortalCard><ListHeader title={t("patient.recentAppointments")} to="/patient/appointments" viewAll={t("patient.viewAll")} />
          <div className="mt-2">{view.recent.length === 0 && <EmptyLine text={t("patient.noAppointments")} />}{view.recent.map((appointment) => <Link key={appointment.id} to="/patient/appointments" className="-mx-2 flex items-center justify-between gap-3 rounded-xl px-2 py-3 transition-all duration-200 hover:bg-brand-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600"><div className="flex min-w-0 items-center gap-3"><Avatar name={appointment.doctor} /><div className="min-w-0"><p className="truncate font-bold">{appointment.doctor}</p><p className="truncate text-sm text-ink-soft">{appointment.department} · {appointment.date}</p></div></div><PortalBadge tone={badgeTone[appointment.status]}>{t(`patient.statuses.${statusKey[appointment.status]}`)}</PortalBadge></Link>)}</div>
        </PortalCard>
        <PortalCard><ListHeader title={t("patient.labResults")} to="/patient/lab-reports" viewAll={t("patient.viewAll")} />
          <div className="mt-2">{view.labs.length === 0 && <EmptyLine text={t("patient.noLabResults")} />}{view.labs.map((result, index) => <Link key={`${result.name}-${index}`} to="/patient/lab-reports" className="-mx-2 flex items-center justify-between gap-3 rounded-xl px-2 py-3 transition-all duration-200 hover:bg-brand-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600"><div className="flex min-w-0 items-center gap-3"><span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-soft text-brand-700"><svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{STAT_ICON.lab}</svg></span><div className="min-w-0"><p className="truncate font-bold">{result.name}</p><p className="truncate text-sm text-ink-soft">{result.awaitingScheduling ? t("patient.labReports.awaitingScheduling") : result.meta}</p></div></div><PortalBadge tone={badgeTone[result.status]}>{t(`patient.statuses.${statusKey[result.status]}`)}</PortalBadge></Link>)}</div>
        </PortalCard>
      </div>
      <div className="mt-5 flex items-center gap-3 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-[13px] text-red-800">
        <svg viewBox="0 0 24 24" className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2" /></svg>
        <p>{emergencyNote}</p>
      </div>
    </>
  );
}

function EmptyLine({ text }) {
  return <p className="rounded-xl bg-surface px-4 py-6 text-center text-sm text-ink-soft">{text}</p>;
}

function StatCard({ to, icon, label, number, detail }) {
  return (
    <Link to={to} className="group relative block overflow-hidden rounded-[18px] border border-line/80 bg-white p-[22px] shadow-soft transition-all duration-300 hover:-translate-y-1 hover:border-brand-600/30 hover:shadow-lift focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600">
      <span aria-hidden="true" className="absolute -end-10 -top-10 h-28 w-28 rounded-full bg-brand-soft opacity-70 transition-transform duration-500 group-hover:scale-125" />
      <div className="relative flex items-start justify-between gap-3">
        <div className="min-w-0">
          <MicroLabel>{label}</MicroLabel>
          <p className="mt-2 bg-brand-gradient bg-clip-text text-[34px] font-bold leading-[1.1] tracking-[-1px] text-transparent">{number}</p>
        </div>
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-tint text-brand-700 transition-transform duration-300 group-hover:rotate-6 group-hover:scale-110">
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icon}</svg>
        </span>
      </div>
      <p className="relative mt-1.5 text-[13px] text-ink-soft">{detail}</p>
      <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-1 origin-left scale-x-0 bg-brand-gradient transition-transform duration-500 group-hover:scale-x-100" />
    </Link>
  );
}

function ListHeader({ title, to, viewAll }) {
  return <div className="flex items-center justify-between gap-3"><h2 className="text-[18px] font-bold">{title}</h2><Link to={to} className="group flex items-center gap-1 text-sm font-bold text-brand-700 hover:underline focus:outline-none focus:ring-2 focus:ring-brand-600">{viewAll}<svg viewBox="0 0 24 24" className="h-4 w-4 transition-transform group-hover:translate-x-1" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg></Link></div>;
}
