import { useCallback, useEffect, useMemo, useState } from "react";
import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import { FieldLabel, ICONS, Pill, RxHeader, controlCls, fill, timeOf } from "../../components/reception/ReceptionCommon.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePolling from "../../hooks/usePolling.js";
import { receptionErrorText, receptionService } from "../../services/receptionService.js";
import { localDateInput, mmss } from "../../utils/datetime.js";
import { DeskActions } from "./ReceptionAppointments.jsx";

const CHIPS = ["all", "in_progress", "waiting", "holding", "not_arrived"];
const TONE = { in_progress: "blue", waiting: "green", holding: "amber", not_arrived: "grey" };

function Circle({ item }) {
  const style = item.state === "in_progress" ? "animate-pulse-ring bg-brand-gradient text-white shadow-glow"
    : item.state === "waiting" ? "bg-brand-tint text-brand-700" : "bg-surface text-ink-muted";
  return <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-black ${style}`}>{item.position ?? "–"}</span>;
}

export default function ReceptionQueue() {
  const { t } = useLanguage();
  const [filters, setFilters] = useState({ department_id: "", doctor_id: "", date: localDateInput(), part: "" });
  const [chip, setChip] = useState("all");
  const [departments, setDepartments] = useState([]);
  const [doctors, setDoctors] = useState([]);
  const [busyId, setBusyId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [tick, setTick] = useState(Date.now());

  useEffect(() => {
    receptionService.getDepartments().then((d) => setDepartments(d.items)).catch(() => {});
    receptionService.getDoctors().then((d) => setDoctors(d.items)).catch(() => {});
    const id = setInterval(() => setTick(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const load = useCallback(() => receptionService.getQueue(filters), [filters]);
  const { data, error, loading, refresh, serverOffset } = usePolling(load, 10000);
  useEffect(() => { refresh(); }, [filters, refresh]);
  const now = tick + serverOffset;

  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value, ...(k === "department_id" ? { doctor_id: "" } : {}) }));
  const clear = () => { setFilters({ department_id: "", doctor_id: "", date: localDateInput(), part: "" }); setChip("all"); };
  const doctorOptions = useMemo(() => doctors.filter((d) => !filters.department_id || String(d.department_id) === filters.department_id), [doctors, filters.department_id]);

  const checkIn = async (id) => {
    setBusyId(id); setActionError("");
    try { await receptionService.checkIn(id, "desk"); } catch (err) { setActionError(receptionErrorText(t, err)); }
    setBusyId(null); refresh();
  };

  const counts = data?.counts || {};
  const columns = (data?.columns || []).map((c) => ({ ...c, items: chip === "all" ? c.items : c.items.filter((i) => i.state === chip) }))
    .filter((c) => chip === "all" || c.items.length);

  return (
    <div className="pt-2">
      <RxHeader icon={ICONS.queue} title={t("reception.queue.title")} subtitle={t("reception.queue.subtitle")}><DeskActions /></RxHeader>

      <Card className="mb-4 p-4">
        <div className="grid items-end gap-3 md:grid-cols-2 xl:grid-cols-[1fr_1fr_180px_1fr_auto]">
          <div><FieldLabel htmlFor="q-dep">{t("reception.common.speciality")}</FieldLabel><select id="q-dep" className={controlCls} value={filters.department_id} onChange={set("department_id")}><option value="">{t("reception.common.allSpecialities")}</option>{departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></div>
          <div><FieldLabel htmlFor="q-doc">{t("reception.common.doctor")}</FieldLabel><select id="q-doc" className={controlCls} value={filters.doctor_id} onChange={set("doctor_id")}><option value="">{t("reception.common.allDoctors")}</option>{doctorOptions.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}</select></div>
          <div><FieldLabel htmlFor="q-date">{t("reception.common.date")}</FieldLabel><input id="q-date" type="date" className={controlCls} value={filters.date} onChange={set("date")} /></div>
          <div><FieldLabel htmlFor="q-part">{t("reception.common.time")}</FieldLabel><select id="q-part" className={controlCls} value={filters.part} onChange={set("part")}><option value="">{t("reception.common.anyTime")}</option>{["morning", "afternoon", "evening"].map((p) => <option key={p} value={p}>{t(`reception.common.parts.${p}`)}</option>)}</select></div>
          <Button variant="secondary" size="sm" fullWidth={false} className="h-11" onClick={clear}>{t("reception.common.clearFilters")}</Button>
        </div>
      </Card>

      <div className="mb-4 flex flex-wrap gap-2">
        {CHIPS.map((id) => (
          <button key={id} type="button" aria-pressed={chip === id} onClick={() => setChip(id)}
            className={`rounded-xl border px-4 py-2 text-sm font-bold transition-all duration-200 ${chip === id ? "border-transparent bg-brand-gradient text-white shadow-glow" : "border-line bg-white text-ink-muted hover:-translate-y-0.5 hover:border-brand-600/30 hover:text-brand-700"}`}>
            {fill(t(`reception.queue.chips.${id}`), { n: id === "all" ? counts.doctors ?? 0 : counts[id] ?? 0 })}
          </button>
        ))}
      </div>

      {error && <div className="mb-4"><Alert>{receptionErrorText(t, error)}</Alert></div>}
      {actionError && <div className="mb-4"><Alert>{actionError}</Alert></div>}

      {loading && !data ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" role="status"><span className="sr-only">{t("common.loading")}</span>{[0, 1, 2].map((i) => <div key={i} className="skeleton h-72 rounded-2xl" aria-hidden="true" />)}</div>
      ) : !columns.length ? (
        <Card className="p-10 text-center text-ink-muted">{data?.columns?.length ? t("reception.queue.empty") : t("reception.queue.noDoctors")}</Card>
      ) : (
        <div className="stagger grid items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
          {columns.map((c) => (
            <Card key={c.doctor.id} className="overflow-hidden">
              <div className="flex items-start gap-3 border-b border-divider bg-surface/60 p-4">
                <Avatar name={c.doctor.full_name} />
                <div className="min-w-0 flex-1"><p className="truncate font-bold">{c.doctor.full_name}</p><p className="truncate text-xs text-ink-muted">{[c.doctor.department, c.doctor.room_label].filter(Boolean).join(" · ")}</p></div>
                <Pill tone={c.now_serving ? "green" : "grey"}>{c.now_serving ? fill(t("reception.queue.nowServing"), { token: c.now_serving }) : t("reception.queue.idle")}</Pill>
              </div>
              {!c.items.length ? <p className="p-5 text-center text-sm text-ink-muted">{t("reception.queue.empty")}</p> : (
                <ul className="divide-y divide-divider px-2 py-1">
                  {c.items.map((i) => {
                    const left = i.grace_ends_at ? Date.parse(i.grace_ends_at) - now : 0;
                    return (
                      <li key={i.id} className={`flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl px-2 py-2.5 transition-colors ${i.state === "holding" ? "my-1 border border-dashed border-amber-300 bg-amber-50/70" : i.state === "in_progress" ? "bg-brand-50/70" : "hover:bg-brand-50/40"}`}>
                        <Circle item={i} />
                        <div className="min-w-[8.5rem] flex-1"><p className="truncate text-sm font-bold"><span className="tabular-nums">{i.token_no}</span> · {i.patient_name}</p><p className="text-xs tabular-nums text-ink-muted">{timeOf(i.starts_at)}{i.state === "holding" ? ` · ${t("reception.queue.grace")}` : ""}</p></div>
                        <div className="ms-auto flex items-center gap-2">
                        <Pill tone={TONE[i.state]}>{fill(t(`reception.queue.state.${i.state}`), { t: mmss(left) })}</Pill>
                        {i.can_check_in && ["holding", "not_arrived"].includes(i.state) && (
                          <Button size="sm" variant="secondary" fullWidth={false} loading={busyId === i.id} onClick={() => checkIn(i.id)}>{t("reception.queue.checkIn")}</Button>
                        )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
