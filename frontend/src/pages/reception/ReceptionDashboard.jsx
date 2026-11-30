import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import { Pill, RESULT_TONE, dueText, fill, timeOf } from "../../components/reception/ReceptionCommon.jsx";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePolling from "../../hooks/usePolling.js";
import { receptionErrorText, receptionService } from "../../services/receptionService.js";
import { dayPart, formatDay } from "../../utils/datetime.js";

const firstName = (name = "") => name.replace(/^dr\.?\s+/i, "").split(" ")[0] || "";

function Stat({ value, label, detail }) {
  return (
    <Card className="p-5">
      <p className="text-[11px] font-bold uppercase tracking-[.08em] text-ink-muted">{label}</p>
      <p className="mt-2 text-4xl font-black text-brand-700">{value}</p>
      <p className="mt-1 text-xs text-ink-muted">{detail}</p>
    </Card>
  );
}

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

  if (loading && !data) return <p className="py-10 text-ink-muted">{t("common.loading")}</p>;
  if (!data) return <div className="max-w-xl space-y-3 py-8"><Alert>{t("reception.loadError")}</Alert><Button fullWidth={false} onClick={refresh}>{t("reception.tryAgain")}</Button></div>;

  const { stats, doctors, awaiting_checkin: awaiting, recent_walkins: walkins, last_scans: scans } = data;
  const greeting = fill(t(`reception.greeting.${dayPart(nowMs)}`), { name: firstName(user?.full_name) });

  return (
    <div className="space-y-5 pt-2">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-3xl font-black">{greeting}</h1>
          <p className="mt-1 text-sm text-ink-muted">{formatDay(new Date(nowMs).toISOString(), lang)} · {timeOf(new Date(nowMs).toISOString())} · {t("reception.frontDesk")}</p>
        </div>
        <div className="flex gap-2">
          <Button fullWidth={false} size="sm" onClick={() => navigate("/receptionist/book")}>+ {t("reception.bookAppointment")}</Button>
          <Button fullWidth={false} size="sm" variant="secondary" onClick={() => navigate("/receptionist/scan")}>{t("reception.scanQr")}</Button>
        </div>
      </header>

      {error && <Alert>{receptionErrorText(t, error)}</Alert>}
      {actionError && <Alert>{actionError}</Alert>}

      <section aria-label="Today" className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <Stat value={stats.appointments_today} label={t("reception.stats.today")} detail={fill(t("reception.stats.todayDetail"), { n: stats.booked_at_desk })} />
        <Stat value={stats.checked_in} label={t("reception.stats.checkedIn")} detail={t("reception.stats.checkedInDetail")} />
        <Stat value={stats.waiting_now} label={t("reception.stats.waiting")} detail={fill(t("reception.stats.waitingDetail"), { n: stats.waiting_doctors })} />
        <Stat value={stats.awaiting_checkin} label={t("reception.stats.awaiting")} detail={t("reception.stats.awaitingDetail")} />
      </section>

      <div className="grid gap-5 xl:grid-cols-[1fr_400px]">
        <div className="space-y-5">
          <Card className="p-5">
            <div className="mb-4 flex items-center justify-between"><h2 className="text-lg font-black">{t("reception.doctors.title")}</h2><Link to="/receptionist/queue" className="text-sm font-bold text-brand-700 hover:underline">{t("reception.doctors.openQueues")}</Link></div>
            {doctors.length === 0 ? <p className="text-sm text-ink-muted">{t("reception.doctors.none")}</p> : (
              <div className="grid grid-cols-[repeat(auto-fit,minmax(270px,1fr))] gap-3">
                {doctors.map((d) => (
                  <div key={d.id} className="rounded-xl border border-line bg-surface/60 p-4">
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
                    <div className="mt-3 flex justify-end"><Button fullWidth={false} size="sm" variant="secondary" onClick={() => navigate(`/receptionist/book?doctor=${d.id}`)}>{t("reception.doctors.book")}</Button></div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 text-lg font-black">{t("reception.walkins.title")}</h2>
            {walkins.length === 0 ? <p className="text-sm text-ink-muted">{t("reception.walkins.empty")}</p> : (
              <div className="overflow-x-auto"><table className="w-full text-start text-sm">
                <thead><tr className="text-[11px] font-bold uppercase tracking-[.06em] text-ink-muted">{["patient", "doctor", "time", "token", "checkIn"].map((k) => <th key={k} className="pb-2 pe-3 text-start font-bold">{t(`reception.walkins.${k}`)}</th>)}</tr></thead>
                <tbody>{walkins.map((w) => (
                  <tr key={w.id} className="border-t border-divider"><td className="py-2.5 pe-3 font-bold">{w.patient_name}</td><td className="pe-3 text-ink-muted">{w.doctor_name}</td><td className="pe-3">{timeOf(w.starts_at)}</td><td className="pe-3 font-semibold">{w.token_no}</td><td><Pill tone={w.checked_in ? "green" : "amber"}>{t(w.checked_in ? "reception.walkins.checkedIn" : "reception.walkins.later")}</Pill></td></tr>
                ))}</tbody>
              </table></div>
            )}
          </Card>
        </div>

        <div className="space-y-5">
          <Card className="p-5">
            <div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-black">{t("reception.awaiting.title")}</h2><Link to="/receptionist/appointments" className="text-sm font-bold text-brand-700 hover:underline">{t("reception.awaiting.viewAll")}</Link></div>
            {awaiting.length === 0 ? <p className="text-sm text-ink-muted">{t("reception.awaiting.empty")}</p> : (
              <ul className="divide-y divide-divider">
                {awaiting.map((a) => (
                  <li key={a.id} className="flex items-center gap-3 py-3">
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
            <div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-black">{t("reception.lastScans.title")}</h2><Link to="/receptionist/scan" className="text-sm font-bold text-brand-700 hover:underline">{t("reception.lastScans.viewAll")}</Link></div>
            {scans.length === 0 ? <p className="text-sm text-ink-muted">{t("reception.lastScans.empty")}</p> : (
              <ul className="divide-y divide-divider">
                {scans.map((s) => (
                  <li key={s.id} className="flex items-center gap-3 py-2.5">
                    <span className="w-11 text-xs font-bold text-ink-muted">{timeOf(s.at)}</span>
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
