import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import { FieldLabel, ICONS, Pill, RxHeader, controlCls, fill, timeOf } from "../../components/reception/ReceptionCommon.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePolling from "../../hooks/usePolling.js";
import { receptionErrorText, receptionService } from "../../services/receptionService.js";
import { formatWeekdayDate, localDateInput } from "../../utils/datetime.js";

const TABS = ["all", "awaiting", "checked_in", "completed"];
const TONE = { booked: "grey", pending: "amber", checked_in: "green", in_progress: "blue", completed: "grey", incomplete: "red", cancelled: "red" };

export function DeskActions() {
  const { t } = useLanguage();
  const navigate = useNavigate();
  return <>
    <Button fullWidth={false} size="sm" onClick={() => navigate("/receptionist/book")}>{ICONS.plus}{t("reception.common.bookAppointment")}</Button>
    <Button fullWidth={false} size="sm" variant="secondary" onClick={() => navigate("/receptionist/scan")}>{t("reception.common.scanQr")}</Button>
  </>;
}

export default function ReceptionAppointments() {
  const { t, lang } = useLanguage();
  const [filters, setFilters] = useState({ q: "", department_id: "", doctor_id: "", date: localDateInput() });
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState("all");
  const [departments, setDepartments] = useState([]);
  const [doctors, setDoctors] = useState([]);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    receptionService.getDepartments().then((d) => setDepartments(d.items)).catch(() => {});
    receptionService.getDoctors().then((d) => setDoctors(d.items)).catch(() => {});
  }, []);
  useEffect(() => { const id = setTimeout(() => setFilters((f) => ({ ...f, q: query })), 250); return () => clearTimeout(id); }, [query]);

  const load = useCallback(() => receptionService.getAppointments(filters), [filters]);
  const { data, error, loading, refresh } = usePolling(load, 15000);
  useEffect(() => { refresh(); }, [filters, refresh]);

  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value, ...(k === "department_id" ? { doctor_id: "" } : {}) }));
  const doctorOptions = useMemo(() => doctors.filter((d) => !filters.department_id || String(d.department_id) === filters.department_id), [doctors, filters.department_id]);
  const rows = (data?.items || []).filter((i) => tab === "all" || (tab === "awaiting" ? ["booked", "pending"].includes(i.status) : tab === "checked_in" ? ["checked_in", "in_progress"].includes(i.status) : ["completed", "incomplete"].includes(i.status)));

  const change = async (row, status) => {
    setBusyId(row.id); setNotice(null);
    try {
      await receptionService.setStatus(row.id, status);
      setNotice({ type: "info", text: fill(t("reception.list.changed"), { name: row.patient?.full_name || "", status: t(`reception.list.status.${status}`) }) });
    } catch (err) {
      setNotice({ type: "error", text: receptionErrorText(t, err) });
    } finally {
      setBusyId(null); refresh();
    }
  };

  const dayText = formatWeekdayDate(`${filters.date}T12:00:00Z`, lang, "UTC");

  return (
    <div className="pt-2">
      <RxHeader icon={ICONS.list} title={t("reception.list.title")} subtitle={fill(t("reception.list.subtitle"), { date: dayText })}><DeskActions /></RxHeader>

      <Card className="mb-4 p-4">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-[minmax(0,1.4fr)_1fr_1fr_180px]">
          <div><FieldLabel htmlFor="ap-q">{t("reception.list.search")}</FieldLabel>
            <div className="relative">
              <svg viewBox="0 0 24 24" className="pointer-events-none absolute start-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
              <input id="ap-q" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("reception.list.search")} className={`${controlCls} ps-10`} />
            </div></div>
          <div><FieldLabel htmlFor="ap-dep">{t("reception.common.speciality")}</FieldLabel><select id="ap-dep" className={controlCls} value={filters.department_id} onChange={set("department_id")}><option value="">{t("reception.common.allSpecialities")}</option>{departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></div>
          <div><FieldLabel htmlFor="ap-doc">{t("reception.common.doctor")}</FieldLabel><select id="ap-doc" className={controlCls} value={filters.doctor_id} onChange={set("doctor_id")}><option value="">{t("reception.common.allDoctors")}</option>{doctorOptions.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}</select></div>
          <div><FieldLabel htmlFor="ap-date">{t("reception.common.date")}</FieldLabel><input id="ap-date" type="date" className={controlCls} value={filters.date} onChange={set("date")} /></div>
        </div>
      </Card>

      <div role="tablist" className="mb-4 flex flex-wrap gap-2">
        {TABS.map((id) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`rounded-xl border px-4 py-2 text-sm font-bold transition-all duration-200 ${tab === id ? "border-transparent bg-brand-gradient text-white shadow-glow" : "border-line bg-white text-ink-muted hover:-translate-y-0.5 hover:border-brand-600/30 hover:text-brand-700"}`}>
            {fill(t(`reception.list.tabs.${id}`), { n: data?.counts?.[id] ?? 0 })}
          </button>
        ))}
      </div>

      {error && <div className="mb-4"><Alert>{receptionErrorText(t, error)}</Alert></div>}
      {notice && <div className="mb-4"><Alert type={notice.type === "error" ? "error" : "info"}>{notice.text}</Alert></div>}

      <Card className="overflow-hidden">
        {loading && !data ? (
          <div className="space-y-3 p-6" role="status"><span className="sr-only">{t("common.loading")}</span>{[0, 1, 2, 3, 4].map((i) => <div key={i} className="skeleton h-10" aria-hidden="true" />)}</div>
        ) : !rows.length ? (
          <p className="m-5 rounded-xl bg-surface px-4 py-10 text-center text-ink-muted">{t("reception.list.empty")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] text-start text-sm">
              <thead><tr className="border-b border-line bg-surface/70 text-[11px] uppercase tracking-[.06em] text-ink-muted">
                {["time", "patient", "doctor", "token", "status", "booked", "action"].map((k) => <th key={k} className="px-4 py-3 text-start font-bold">{t(`reception.list.cols.${k}`)}</th>)}
              </tr></thead>
              <tbody key={`${tab}-${filters.date}`} className="stagger">
                {rows.map((r) => (
                  <tr key={r.id} className={`border-b border-divider transition-colors last:border-0 hover:bg-brand-50/50 ${r.status === "cancelled" ? "opacity-60" : ""}`}>
                    <td className="px-4 py-3 font-bold tabular-nums">{timeOf(r.starts_at)}</td>
                    <td className="px-4 py-3"><div className="flex items-center gap-3"><Avatar name={r.patient?.full_name} /><div className="min-w-0"><p className="truncate font-bold">{r.patient?.full_name}</p>{r.reason && <p className="max-w-[16rem] truncate text-xs text-ink-muted">{r.reason}</p>}</div></div></td>
                    <td className="px-4 py-3"><p className="font-semibold">{r.doctor?.full_name}</p><p className="text-xs text-ink-muted">{r.doctor?.department}</p></td>
                    <td className="px-4 py-3 font-bold tabular-nums">{r.token_no || "—"}</td>
                    <td className="px-4 py-3">
                      {r.can_change ? (
                        <select aria-label={t("reception.list.cols.status")} disabled={busyId === r.id} value={r.status} onChange={(e) => change(r, e.target.value)}
                          className={`h-9 cursor-pointer rounded-lg border px-2.5 text-xs font-bold outline-none transition-all focus:shadow-[0_0_0_3px_rgba(15,118,110,0.15)] disabled:opacity-60 ${r.status === "checked_in" ? "border-brand-600/40 bg-brand-tint text-brand-800" : "border-line bg-white text-ink"}`}>
                          <option value="booked">{t("reception.list.status.booked")}</option>
                          <option value="checked_in">{t("reception.list.status.checked_in")}</option>
                        </select>
                      ) : <Pill tone={TONE[r.status]}>{t(`reception.list.status.${r.status}`)}</Pill>}
                    </td>
                    <td className="px-4 py-3"><Pill tone={r.source === "desk" ? "blue" : "grey"} dot={false}>{t(`reception.list.source.${r.source}`)}</Pill></td>
                    <td className="px-4 py-3 text-end">{r.token_no && r.status !== "cancelled" && <a href={`/receptionist/print/token?id=${r.id}`} target="_blank" rel="noreferrer" className="inline-flex items-center rounded-lg border border-line bg-white px-3 py-1.5 text-xs font-bold shadow-sm transition-all hover:-translate-y-0.5 hover:border-brand-600/40 hover:bg-brand-50">{t("reception.common.printToken")}</a>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="border-t border-divider px-5 py-3 text-xs text-ink-muted">{t("reception.list.footnote")}</p>
      </Card>
    </div>
  );
}
