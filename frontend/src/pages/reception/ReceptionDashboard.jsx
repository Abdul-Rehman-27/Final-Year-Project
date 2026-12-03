import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import StatCard from "../../components/common/StatCard.jsx";
import { ICONS, Pill, RESULT_TONE, dueText, fill, timeOf } from "../../components/reception/ReceptionCommon.jsx";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePolling from "../../hooks/usePolling.js";
import { receptionErrorText, receptionService } from "../../services/receptionService.js";
import { dayPart, formatDay } from "../../utils/datetime.js";

const firstName = (name = "") => name.replace(/^dr\.?\s+/i, "").split(" ")[0] || "";

const ArrowLink = ({ to, children }) => (
  <Link to={to} className="group flex shrink-0 items-center gap-1 text-sm font-bold text-brand-700 hover:underline">{children}<svg viewBox="0 0 24 24" className="h-4 w-4 transition-transform group-hover:translate-x-1" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg></Link>
);
const Empty = ({ children }) => <p className="rounded-xl bg-surface px-4 py-6 text-center text-sm text-ink-muted">{children}</p>;
const STAT_ICON = {
  today: ICONS.calendar,
  checked: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 11l3 3 8-8" /><path d="M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9" /></svg>,
  waiting: ICONS.queue,
  awaiting: ICONS.clock,
};

export default function ReceptionDashboard() {
  const { t, lang } = useLanguage();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { data, error, loading, refresh, serverOffset } = usePolling(receptionService.getDashboard);
  const [busyId, setBusyId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [tick, setTick] = useState(Date.now());
  useEffect(() => { const id = setInterval(() => setTick(Date.now()), 30000); return () => clearInterval(id); }, []);
  const nowMs = tick + serverOffset;

  const checkIn = async (id) => {
    setBusyId(id); setActionError("");
    try { await receptionService.checkIn(id, "desk"); } catch (err) { setActionError(receptionErrorText(t, err)); }
    setBusyId(null);
    await refresh();   // also refreshes after a conflict (e.g. the doctor checked the patient in first)
  };

  if (loading && !data) return <div className="space-y-4 pt-2" role="status"><span className="sr-only">{t("common.loading")}</span><div className="skeleton h-36 rounded-3xl" aria-hidden="true" /><div className="grid grid-cols-2 gap-4 xl:grid-cols-4" aria-hidden="true">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-28 rounded-2xl" />)}</div><div className="skeleton h-72 rounded-2xl" aria-hidden="true" /></div>;
  if (!data) return <div className="max-w-xl space-y-3 py-8"><Alert>{t("reception.loadError")}</Alert><Button fullWidth={false} onClick={refresh}>{t("reception.tryAgain")}</Button></div>;

  const { stats, doctors, awaiting_checkin: awaiting, recent_walkins: walkins, last_scans: scans } = data;
  const greeting = fill(t(`reception.greeting.${dayPart(nowMs)}`), { name: firstName(user?.full_name) });

  return (
    <div className="space-y-5 pt-2">
      <section className="relative overflow-hidden rounded-3xl bg-brand-gradient p-6 text-white shadow-lift sm:p-8">
        <div aria-hidden="true" className="dot-grid absolute inset-0 opacity-50" />
        <div aria-hidden="true" className="absolute -end-16 -top-20 h-64 w-64 animate-float rounded-full bg-white/10 blur-2xl" />
        <div aria-hidden="true" className="absolute -bottom-24 end-40 h-56 w-56 animate-float-slow rounded-full bg-emerald-300/20 blur-2xl" />
        <div className="relative flex flex-wrap items-end justify-between gap-6">
          <div className="min-w-0">
            <p className="flex items-center gap-2 text-sm font-bold uppercase tracking-[.12em] text-white/70"><span aria-hidden="true" className="h-2 w-2 animate-pulse-ring rounded-full bg-emerald-300" />{formatDay(new Date(nowMs).toISOString(), lang)} · {timeOf(new Date(nowMs).toISOString())}</p>
            <h1 className="mt-2 text-3xl font-black tracking-tight sm:text-4xl">{greeting}</h1>
            <p className="mt-2 text-white/85">{t("reception.frontDesk")}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => navigate("/receptionist/book")} className="inline-flex items-center gap-2 rounded-xl bg-white px-5 py-3 font-bold text-brand-deep shadow-lg shadow-black/10 transition-all hover:-translate-y-0.5 hover:bg-brand-50 active:scale-[.98]">{ICONS.plus}{t("reception.bookAppointment")}</button>
            <button type="button" onClick={() => navigate("/receptionist/scan")} className="inline-flex items-center gap-2 rounded-xl border border-white/50 bg-white/10 px-5 py-3 font-bold text-white backdrop-blur transition-all hover:-translate-y-0.5 hover:bg-white/20 active:scale-[.98]"><span className="[&>svg]:h-5 [&>svg]:w-5">{ICONS.scan}</span>{t("reception.scanQr")}</button>
          </div>
        </div>
      </section>

      {error && <Alert>{receptionErrorText(t, error)}</Alert>}
      {actionError && <Alert>{actionError}</Alert>}

      <section aria-label="Today" className="stagger grid grid-cols-2 gap-4 xl:grid-cols-4">
        <StatCard icon={STAT_ICON.today} value={stats.appointments_today} label={t("reception.stats.today")} detail={fill(t("reception.stats.todayDetail"), { n: stats.booked_at_desk })} />
        <StatCard icon={STAT_ICON.checked} value={stats.checked_in} label={t("reception.stats.checkedIn")} detail={t("reception.stats.checkedInDetail")} />
        <StatCard icon={STAT_ICON.waiting} value={stats.waiting_now} label={t("reception.stats.waiting")} detail={fill(t("reception.stats.waitingDetail"), { n: stats.waiting_doctors })} />
        <StatCard icon={STAT_ICON.awaiting} value={stats.awaiting_checkin} label={t("reception.stats.awaiting")} detail={t("reception.stats.awaitingDetail")} />
      </section>

      <div className="grid gap-5 xl:grid-cols-[1fr_400px]">
        <div className="space-y-5">
          <Card className="p-5">
            <div className="mb-4 flex items-center justify-between"><h2 className="text-lg font-black">{t("reception.doctors.title")}</h2><ArrowLink to="/receptionist/queue">{t("reception.doctors.openQueues")}</ArrowLink></div>
            {doctors.length === 0 ? <Empty>{t("reception.doctors.none")}</Empty> : (
              <div className="stagger grid grid-cols-[repeat(auto-fit,minmax(270px,1fr))] gap-3">
                {doctors.map((d) => (
                  <div key={d.id} className={`group rounded-2xl border p-4 transition-all duration-300 hover:-translate-y-1 hover:shadow-lift ${d.state === "on_duty" ? "border-brand-600/25 bg-gradient-to-br from-brand-50 to-white" : "border-line bg-surface/60"}`}>
                    <div className="flex items-start gap-3">
                      <Avatar name={d.full_name} size="sm" />
                      <div className="min-w-0 flex-1"><p className="truncate font-bold">{d.full_name}</p><p className="truncate text-xs text-ink-muted">{[d.department, d.room_label].filter(Boolean).join(" · ")}</p></div>
                      <Pill tone={d.state === "on_duty" ? "green" : "grey"}>{t(`reception.doctors.state.${d.state}`)}</Pill>
                    </div>
                    <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
                      <div><dt className="font-bold uppercase text-ink-muted">{t("reception.doctors.nowServing")}</dt><dd className="mt-0.5 text-base font-black text-brand-700">{d.now_serving || "—"}</dd></div>
                      <div><dt className="font-bold uppercase text-ink-muted">{t("reception.doctors.waiting")}</dt><dd className="mt-0.5 text-base font-black">{d.waiting}</dd></div>
                      <div><dt className="font-bold uppercase text-ink-muted">{t("reception.doctors.nextFree")}</dt><dd className="mt-0.5 text-base font-black text-brand-700">{d.next_free_slot || t("reception.doctors.noFree")}</dd></div>
                    </dl>
                    <div className="mt-3 flex justify-end"><Button fullWidth={false} size="sm" variant="secondary" onClick={() => navigate(`/receptionist/book?doctor=${d.id}${d.next_free_slot ? `&time=${d.next_free_slot}` : ""}`)}>{ICONS.plus}{t("reception.doctors.book")}</Button></div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5">
            <div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-black">{t("reception.walkins.title")}</h2><ArrowLink to="/receptionist/appointments">{t("reception.awaiting.viewAll")}</ArrowLink></div>
            {walkins.length === 0 ? <Empty>{t("reception.walkins.empty")}</Empty> : (
              <div className="overflow-x-auto"><table className="w-full text-start text-sm">
                <thead><tr className="text-[11px] font-bold uppercase tracking-[.06em] text-ink-muted">{["patient", "doctor", "time", "token", "checkIn"].map((k) => <th key={k} className="pb-2 pe-3 text-start font-bold">{t(`reception.walkins.${k}`)}</th>)}</tr></thead>
                <tbody>{walkins.map((w) => (
                  <tr key={w.id} className="border-t border-divider transition-colors hover:bg-brand-50/50"><td className="py-2.5 pe-3 font-bold">{w.patient_name}</td><td className="pe-3 text-ink-muted">{w.doctor_name}</td><td className="pe-3">{timeOf(w.starts_at)}</td><td className="pe-3 font-semibold">{w.token_no}</td><td><Pill tone={w.checked_in ? "green" : "amber"}>{t(w.checked_in ? "reception.walkins.checkedIn" : "reception.walkins.later")}</Pill></td></tr>
                ))}</tbody>
              </table></div>
            )}
          </Card>
        </div>

        <div className="space-y-5">
          <Card className="p-5">
            <div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-black">{t("reception.awaiting.title")}</h2><ArrowLink to="/receptionist/appointments">{t("reception.awaiting.viewAll")}</ArrowLink></div>
            {awaiting.length === 0 ? <Empty>{t("reception.awaiting.empty")}</Empty> : (
              <ul className="stagger divide-y divide-divider">
                {awaiting.map((a) => (
                  <li key={a.id} className="-mx-2 flex items-center gap-3 rounded-xl px-2 py-3 transition-colors hover:bg-brand-50/50">
                    <Avatar name={a.patient_name} size="sm" />
                    <div className="min-w-0 flex-1"><p className="truncate font-bold">{a.patient_name}</p><p className="truncate text-xs text-ink-muted">{a.doctor_name} · {timeOf(a.starts_at)}</p><Pill tone="amber" className="mt-1">{dueText(t, a.starts_at, nowMs)}</Pill></div>
                    <Button fullWidth={false} size="sm" variant="secondary" loading={busyId === a.id} onClick={() => checkIn(a.id)}>{t("reception.awaiting.checkIn")}</Button>
                  </li>
                ))}
                {stats.awaiting_checkin > awaiting.length && <li className="pt-3 text-xs font-bold text-ink-muted">{fill(t("reception.awaiting.more"), { n: stats.awaiting_checkin - awaiting.length })}</li>}
              </ul>
            )}
          </Card>

          <Card className="p-5">
            <div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-black">{t("reception.lastScans.title")}</h2><ArrowLink to="/receptionist/scan">{t("reception.lastScans.viewAll")}</ArrowLink></div>
            {scans.length === 0 ? <Empty>{t("reception.lastScans.empty")}</Empty> : (
              <ul className="divide-y divide-divider">
                {scans.map((s) => (
                  <li key={s.id} className="flex items-center gap-3 py-2.5">
                    <span className="w-12 shrink-0 rounded-lg bg-surface py-1 text-center text-xs font-bold tabular-nums text-ink-muted">{timeOf(s.at)}</span>
                    <div className="min-w-0 flex-1"><p className="truncate font-bold">{s.patient_name}</p><p className="truncate text-xs text-ink-muted">{s.token_no} · {s.doctor_name}</p></div>
                    <Pill tone={RESULT_TONE[s.result]}>{t(`reception.scan.scanResult.${s.result}`)}</Pill>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
