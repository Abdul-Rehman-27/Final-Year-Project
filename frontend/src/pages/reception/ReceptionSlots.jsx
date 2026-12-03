import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import { FieldLabel, ICONS, Pill, RxHeader, SlotChip, controlCls, fill, timeOf } from "../../components/reception/ReceptionCommon.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePolling from "../../hooks/usePolling.js";
import { receptionErrorText, receptionService } from "../../services/receptionService.js";
import { localDateInput } from "../../utils/datetime.js";

export default function ReceptionSlots() {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const today = localDateInput();
  const [filters, setFilters] = useState({ q: "", department_id: "", date: today, part: "" });
  const [query, setQuery] = useState("");
  const [departments, setDepartments] = useState([]);
  const [picked, setPicked] = useState(null);   // { doctorId, time }

  useEffect(() => { receptionService.getDepartments().then((d) => setDepartments(d.items)).catch(() => {}); }, []);
  useEffect(() => { const id = setTimeout(() => setFilters((f) => ({ ...f, q: query })), 250); return () => clearTimeout(id); }, [query]);

  const load = useCallback(() => receptionService.getSlots(filters), [filters]);
  const { data, error, loading, refresh } = usePolling(load, 20000);
  useEffect(() => { refresh(); setPicked(null); }, [filters, refresh]);

  const set = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const clear = () => { setQuery(""); setFilters({ q: "", department_id: "", date: today, part: "" }); };
  const book = (doctorId, time) => navigate(`/receptionist/book?doctor=${doctorId}&date=${filters.date}&time=${time}`);
  const isToday = filters.date === today;

  return (
    <div className="pt-2">
      <RxHeader icon={ICONS.clock} title={t("reception.slots.title")} subtitle={t("reception.slots.subtitle")}>
        <Button fullWidth={false} size="sm" onClick={() => navigate("/receptionist/book")}>{ICONS.plus}{t("reception.common.bookAppointment")}</Button>
      </RxHeader>

      <Card className="mb-4 p-4">
        <div className="grid items-end gap-3 md:grid-cols-2 xl:grid-cols-[minmax(0,1.3fr)_1fr_180px_1fr_auto]">
          <div><FieldLabel htmlFor="s-q">{t("reception.slots.doctorName")}</FieldLabel><input id="s-q" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("reception.slots.searchDoctor")} className={controlCls} /></div>
          <div><FieldLabel htmlFor="s-dep">{t("reception.common.speciality")}</FieldLabel><select id="s-dep" className={controlCls} value={filters.department_id} onChange={set("department_id")}><option value="">{t("reception.common.allSpecialities")}</option>{departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></div>
          <div><FieldLabel htmlFor="s-date">{t("reception.common.date")}</FieldLabel><input id="s-date" type="date" min={today} className={controlCls} value={filters.date} onChange={set("date")} /></div>
          <div><FieldLabel htmlFor="s-part">{t("reception.common.time")}</FieldLabel><select id="s-part" className={controlCls} value={filters.part} onChange={set("part")}><option value="">{t("reception.common.anyTime")}</option>{["morning", "afternoon", "evening"].map((p) => <option key={p} value={p}>{t(`reception.common.parts.${p}`)}</option>)}</select></div>
          <Button variant="secondary" size="sm" fullWidth={false} className="h-11" onClick={clear}>{t("reception.common.clearFilters")}</Button>
        </div>
      </Card>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2 text-xs font-bold">
          <span className="rounded-lg border-[1.5px] border-brand-700/50 bg-white px-2.5 py-1 text-brand-deep">{t("reception.slots.legend.free")}</span>
          <span className="rounded-lg border-[1.5px] border-line bg-surface px-2.5 py-1 text-ink-muted/70 line-through">{t("reception.slots.legend.booked")}</span>
          <span className="rounded-lg bg-brand-gradient px-2.5 py-1 text-white">{t("reception.slots.legend.selected")}</span>
        </div>
        <p className="text-sm text-ink-muted">{isToday && data ? fill(t("reception.slots.showing"), { time: timeOf(data.server_now) }) : t("reception.slots.showingDay")}</p>
      </div>

      {error && <div className="mb-4"><Alert>{receptionErrorText(t, error)}</Alert></div>}

      {loading && !data ? (
        <div className="space-y-3" role="status"><span className="sr-only">{t("common.loading")}</span>{[0, 1, 2].map((i) => <div key={i} className="skeleton h-32 rounded-2xl" aria-hidden="true" />)}</div>
      ) : !data?.doctors?.length ? (
        <Card className="p-10 text-center text-ink-muted">{t("reception.slots.empty")}</Card>
      ) : (
        <div className="stagger space-y-3">
          {data.doctors.map((d) => {
            const slots = isToday ? d.slots.filter((s) => s.state !== "past") : d.slots;
            const mine = picked?.doctorId === d.id ? picked.time : null;
            return (
              <Card key={d.id} className={`p-4 transition-all duration-300 ${mine ? "border-brand-600/50 shadow-lift" : ""}`}>
                <div className="mb-3 flex flex-wrap items-center gap-3">
                  <Avatar name={d.full_name} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-bold">{d.full_name}</p>
                    <p className="truncate text-xs text-ink-muted">{[d.department, d.room_label, d.slot_minutes ? fill(t("reception.slots.minSlots"), { n: d.slot_minutes }) : null].filter(Boolean).join(" · ")}</p>
                  </div>
                  {d.earliest_free ? <Pill tone="green">{fill(t("reception.slots.earliest"), { time: d.earliest_free })}</Pill> : slots.length ? <Pill tone="red">{t("reception.slots.full")}</Pill> : <Pill tone="grey">{t("reception.slots.dayOver")}</Pill>}
                  {mine && <Button size="sm" fullWidth={false} className="animate-scale-in" onClick={() => book(d.id, mine)}>{fill(t("reception.slots.book"), { time: mine })}</Button>}
                </div>
                {!slots.length && <p className="rounded-xl bg-surface px-4 py-3 text-sm text-ink-muted">{t("reception.slots.noneLeft")}</p>}
                <div className="flex flex-wrap gap-2">
                  {slots.map((s) => <SlotChip key={s.time} slot={s} selected={mine === s.time} onSelect={(time) => setPicked(mine === time ? null : { doctorId: d.id, time })} />)}
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
