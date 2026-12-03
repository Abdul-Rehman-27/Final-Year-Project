import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import { FieldLabel, ICONS, Pill, RxHeader, SlotChip, controlCls, fill } from "../../components/reception/ReceptionCommon.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { receptionErrorText, receptionService } from "../../services/receptionService.js";
import { formatWeekdayDate, localDateInput } from "../../utils/datetime.js";

const BLANK_PATIENT = { full_name: "", phone: "", gender: "", date_of_birth: "", email: "" };

function Step({ n, title, children }) {
  return (
    <section className="animate-fade-up">
      <p className="mb-2 flex items-center gap-2 text-[11px] font-bold uppercase tracking-[.1em] text-brand-700">
        <span className="flex h-5 w-5 items-center justify-center rounded-full bg-brand-gradient text-[10px] text-white">{n}</span>
        {title}
      </p>
      {children}
    </section>
  );
}

function Row({ label, children }) {
  return <div className="flex items-baseline justify-between gap-4 py-2"><dt className="text-sm text-ink-muted">{label}</dt><dd className="text-end text-sm font-bold">{children}</dd></div>;
}

export default function ReceptionBook() {
  const { t, lang } = useLanguage();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const today = localDateInput();

  // ---- 1. patient
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [patient, setPatient] = useState(null);
  const [newForm, setNewForm] = useState(null);
  const [savingPatient, setSavingPatient] = useState(false);
  // ---- 2. doctor & time
  const [departments, setDepartments] = useState([]);
  const [doctors, setDoctors] = useState([]);
  const [departmentId, setDepartmentId] = useState("");
  const [doctorId, setDoctorId] = useState(params.get("doctor") || "");
  const [date, setDate] = useState(params.get("date") || today);
  const [day, setDay] = useState(null);
  const [time, setTime] = useState(params.get("time") || "");
  // ---- 3/4
  const [reason, setReason] = useState("");
  const [checkInNow, setCheckInNow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(null);

  useEffect(() => {
    receptionService.getDepartments().then((d) => setDepartments(d.items)).catch((e) => setError(receptionErrorText(t, e)));
    receptionService.getDoctors().then((d) => setDoctors(d.items)).catch(() => {});
  }, [t]);

  // When a doctor comes from the URL (?doctor=), show their speciality too.
  useEffect(() => {
    if (doctorId && !departmentId) {
      const d = doctors.find((x) => String(x.id) === String(doctorId));
      if (d) setDepartmentId(String(d.department_id));
    }
  }, [doctors, doctorId, departmentId]);

  const visibleDoctors = useMemo(() => doctors.filter((d) => !departmentId || String(d.department_id) === departmentId), [doctors, departmentId]);
  const doctor = doctors.find((d) => String(d.id) === String(doctorId));

  // Patient search (debounced)
  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) { setResults([]); return undefined; }
    setSearching(true);
    const id = setTimeout(() => {
      receptionService.searchPatients(q).then((d) => setResults(d.items)).catch(() => setResults([])).finally(() => setSearching(false));
    }, 250);
    return () => clearTimeout(id);
  }, [query]);

  // Slots of the chosen doctor and date
  const loadDay = () => {
    if (!doctorId || !date) { setDay(null); return; }
    receptionService.getDoctorSlots(doctorId, date).then((d) => {
      setDay(d);
      setTime((cur) => (d.slots.some((s) => s.time === cur && s.state === "free") ? cur : d.earliest_free || ""));
    }).catch((e) => { setDay(null); setError(receptionErrorText(t, e)); });
  };
  useEffect(loadDay, [doctorId, date]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (date !== today) setCheckInNow(false); }, [date, today]);

  const savePatient = async (e) => {
    e.preventDefault();
    setSavingPatient(true); setError("");
    try {
      const p = await receptionService.createPatient({ ...newForm, gender: newForm.gender || null, date_of_birth: newForm.date_of_birth || null, email: newForm.email || null });
      setPatient(p); setNewForm(null); setQuery("");
    } catch (err) {
      setError(receptionErrorText(t, err));
    } finally {
      setSavingPatient(false);
    }
  };

  const confirm = async () => {
    setBusy(true); setError("");
    try {
      const card = await receptionService.book({ patient_id: patient.id, doctor_id: Number(doctorId), date, time, reason, check_in_now: checkInNow });
      setDone(card);
    } catch (err) {
      setError(receptionErrorText(t, err));
      if (["SLOT_UNAVAILABLE", "SLOT_IN_PAST"].includes(err.code)) loadDay();
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setDone(null); setPatient(null); setQuery(""); setReason(""); setCheckInNow(false); setError(""); loadDay();
  };

  const whenText = time ? `${formatWeekdayDate(`${date}T12:00:00Z`, lang, "UTC")} · ${time}` : t("reception.book.notChosen");
  const room = day?.slots.find((s) => s.time === time)?.room_label || day?.room_label || "";
  const canConfirm = patient && doctorId && date && time && !busy;

  if (done) {
    return (
      <div className="pt-2">
        <RxHeader icon={ICONS.calendar} title={t("reception.book.title")} subtitle={t("reception.book.subtitle")} />
        <Card className="mx-auto max-w-xl animate-scale-in overflow-hidden p-0">
          <div className="relative bg-brand-gradient p-6 text-white">
            <div aria-hidden="true" className="dot-grid absolute inset-0 opacity-50" />
            <div className="relative flex items-center gap-4">
              <span className="flex h-12 w-12 items-center justify-center rounded-full bg-white text-brand-700 shadow-lg"><svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg></span>
              <div className="min-w-0 flex-1"><h2 className="text-2xl font-black">{t("reception.book.done")}</h2><p className="text-white/85">{done.checked_in_at ? fill(t("reception.book.doneCheckedIn"), { n: done.queue_position ?? "—" }) : t("reception.book.doneLater")}</p></div>
              <p className="text-4xl font-black tabular-nums">{done.token_no}</p>
            </div>
          </div>
          <dl className="divide-y divide-divider px-6 py-2">
            <Row label={t("reception.book.patient")}>{done.patient.full_name}</Row>
            <Row label={t("reception.book.doctor")}>{done.doctor.full_name}</Row>
            <Row label={t("reception.book.when")}>{formatWeekdayDate(done.starts_at, lang)} · {time}</Row>
            {done.room_label && <Row label={t("reception.book.room")}>{done.room_label}</Row>}
          </dl>
          <div className="flex flex-wrap gap-3 p-6 pt-2">
            <a href={`/receptionist/print/token?id=${done.id}`} target="_blank" rel="noreferrer" className="inline-flex flex-1 items-center justify-center rounded-xl border border-line bg-white px-4 py-3 text-sm font-bold shadow-sm transition-all hover:-translate-y-0.5 hover:bg-brand-50">{t("reception.common.printToken")}</a>
            <Button variant="secondary" className="flex-1" onClick={() => navigate("/receptionist/appointments")}>{t("reception.book.viewAppointments")}</Button>
            <Button className="flex-1" onClick={reset}>{t("reception.book.bookAnother")}</Button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="pt-2">
      <RxHeader icon={ICONS.calendar} title={t("reception.book.title")} subtitle={t("reception.book.subtitle")} />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Card className="space-y-7 p-5 sm:p-6">
          {/* 1. Patient */}
          <Step n="1" title={t("reception.book.step.patient")}>
            {patient ? (
              <div className="flex animate-scale-in items-center gap-3 rounded-2xl border border-brand-600/40 bg-brand-50 p-4">
                <Avatar name={patient.full_name} />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-bold">{patient.full_name}</p>
                  <p className="truncate text-sm text-ink-muted">{[patient.age != null ? `${patient.age} y` : null, patient.gender ? t(`reception.book.genders.${patient.gender}`) : null, patient.phone, patient.patient_no].filter(Boolean).join(" · ")}</p>
                </div>
                <Pill tone="green">{t("reception.book.selected")}</Pill>
                <button type="button" onClick={() => setPatient(null)} className="text-sm font-bold text-brand-700 hover:underline">{t("reception.book.change")}</button>
              </div>
            ) : newForm ? (
              <form onSubmit={savePatient} className="animate-fade-up space-y-3 rounded-2xl border border-line bg-surface/60 p-4">
                <p className="font-bold">{t("reception.book.newPatientTitle")}</p>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div><FieldLabel htmlFor="np-name">{t("reception.book.fullName")}</FieldLabel><input id="np-name" required minLength={2} maxLength={100} className={controlCls} value={newForm.full_name} onChange={(e) => setNewForm({ ...newForm, full_name: e.target.value })} /></div>
                  <div><FieldLabel htmlFor="np-phone">{t("reception.book.phone")}</FieldLabel><input id="np-phone" required minLength={7} maxLength={20} inputMode="tel" pattern="[0-9+()\- ]+" className={controlCls} value={newForm.phone} onChange={(e) => setNewForm({ ...newForm, phone: e.target.value })} /></div>
                  <div><FieldLabel htmlFor="np-gender">{t("reception.book.gender")}</FieldLabel><select id="np-gender" className={controlCls} value={newForm.gender} onChange={(e) => setNewForm({ ...newForm, gender: e.target.value })}><option value="">—</option>{["male", "female", "other"].map((g) => <option key={g} value={g}>{t(`reception.book.genders.${g}`)}</option>)}</select></div>
                  <div><FieldLabel htmlFor="np-dob">{t("reception.book.dob")}</FieldLabel><input id="np-dob" type="date" max={today} className={controlCls} value={newForm.date_of_birth} onChange={(e) => setNewForm({ ...newForm, date_of_birth: e.target.value })} /></div>
                  <div className="sm:col-span-2"><FieldLabel htmlFor="np-email">{t("reception.book.email")}</FieldLabel><input id="np-email" type="email" maxLength={255} className={controlCls} value={newForm.email} onChange={(e) => setNewForm({ ...newForm, email: e.target.value })} /></div>
                </div>
                <div className="flex justify-end gap-2">
                  <Button variant="secondary" size="sm" fullWidth={false} onClick={() => setNewForm(null)}>{t("reception.book.cancel")}</Button>
                  <Button type="submit" size="sm" fullWidth={false} loading={savingPatient}>{t("reception.book.savePatient")}</Button>
                </div>
              </form>
            ) : (
              <div>
                <div className="flex gap-2">
                  <div className="relative min-w-0 flex-1">
                    <svg viewBox="0 0 24 24" className="pointer-events-none absolute start-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
                    <input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("reception.book.searchPatient")} aria-label={t("reception.book.searchPatient")} className={`${controlCls} ps-10`} />
                  </div>
                  <Button variant="secondary" size="sm" fullWidth={false} onClick={() => setNewForm({ ...BLANK_PATIENT, full_name: /\d/.test(query) ? "" : query, phone: /\d/.test(query) ? query : "" })}>+ {t("reception.book.newPatient")}</Button>
                </div>
                {query.trim().length > 0 && (
                  <div className="mt-2 overflow-hidden rounded-2xl border border-line bg-white shadow-soft">
                    {query.trim().length < 2 ? <p className="px-4 py-3 text-sm text-ink-muted">{t("reception.book.typeMore")}</p>
                      : searching && !results.length ? <p className="px-4 py-3 text-sm text-ink-muted">{t("reception.book.searching")}</p>
                      : !results.length ? <p className="px-4 py-3 text-sm text-ink-muted">{t("reception.book.noMatch")}</p>
                      : <ul className="stagger divide-y divide-divider">{results.map((p) => (
                        <li key={p.id}><button type="button" onClick={() => { setPatient(p); setQuery(""); }} className="flex w-full items-center gap-3 px-4 py-3 text-start transition-colors hover:bg-brand-50 focus:bg-brand-50 focus:outline-none">
                          <Avatar name={p.full_name} />
                          <span className="min-w-0 flex-1"><span className="block truncate font-bold">{p.full_name}</span><span className="block truncate text-sm text-ink-muted">{[p.age != null ? `${p.age} y` : null, p.phone, p.patient_no].filter(Boolean).join(" · ")}</span></span>
                        </button></li>
                      ))}</ul>}
                  </div>
                )}
              </div>
            )}
          </Step>

          {/* 2. Doctor and time */}
          <Step n="2" title={t("reception.book.step.doctor")}>
            <div className="grid gap-3 sm:grid-cols-3">
              <div><FieldLabel htmlFor="bk-dep">{t("reception.common.speciality")}</FieldLabel>
                <select id="bk-dep" className={controlCls} value={departmentId} onChange={(e) => { setDepartmentId(e.target.value); setDoctorId(""); setTime(""); }}>
                  <option value="">{t("reception.common.allSpecialities")}</option>
                  {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select></div>
              <div><FieldLabel htmlFor="bk-doc">{t("reception.common.doctor")}</FieldLabel>
                <select id="bk-doc" className={controlCls} value={doctorId} onChange={(e) => { setDoctorId(e.target.value); setTime(""); }}>
                  <option value="">{t("reception.book.selectDoctor")}</option>
                  {visibleDoctors.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
                </select></div>
              <div><FieldLabel htmlFor="bk-date">{t("reception.common.date")}</FieldLabel>
                <input id="bk-date" type="date" min={today} className={controlCls} value={date} onChange={(e) => { setDate(e.target.value); setTime(""); }} /></div>
            </div>
            {doctor && day && (
              <div className="mt-4 animate-fade-up">
                {day.slots.length === 0 ? <p className="rounded-xl border border-dashed border-line bg-surface px-4 py-3 text-sm text-ink-muted">{fill(t("reception.book.noDoctorDay"), { doctor: doctor.full_name })}</p> : <>
                  <p className={`rounded-xl border border-dashed px-4 py-2.5 text-sm ${day.earliest_free ? "border-brand-600/40 bg-brand-50 text-brand-deep" : "border-amber-300 bg-amber-50 text-amber-900"}`}>
                    {day.earliest_free ? fill(t("reception.book.earliest"), { doctor: doctor.full_name, time: day.earliest_free }) : t("reception.book.noSlots")}
                  </p>
                  <p className="mb-2 mt-4 text-[11px] font-bold uppercase tracking-[.08em] text-ink-muted">{t("reception.book.availableTimes")}</p>
                  <div className="flex flex-wrap gap-2" role="group" aria-label={t("reception.book.availableTimes")}>
                    {day.slots.filter((s) => s.state !== "past").map((s) => <SlotChip key={s.time} slot={s} selected={time === s.time} onSelect={setTime} />)}
                  </div>
                  <p className="mt-2 text-xs text-ink-muted">{t("reception.book.slotsLegend")}</p>
                </>}
              </div>
            )}
          </Step>

          {/* 3. Reason */}
          <Step n="3" title={t("reception.book.step.reason")}>
            <textarea value={reason} maxLength={200} rows={2} onChange={(e) => setReason(e.target.value)} placeholder={t("reception.book.reasonPlaceholder")} className={`${controlCls} h-auto resize-y py-2.5`} />
          </Step>

          {/* 4. Check-in */}
          <Step n="4" title={t("reception.book.step.checkIn")}>
            <div className="grid gap-3 sm:grid-cols-2" role="radiogroup">
              {[[true, "checkInNow", "checkInNowHint"], [false, "checkInLater", "checkInLaterHint"]].map(([value, title, hint]) => {
                const disabled = value && date !== today;
                const active = checkInNow === value;
                return (
                  <button key={title} type="button" role="radio" aria-checked={active} disabled={disabled} onClick={() => setCheckInNow(value)}
                    className={`relative rounded-2xl border-[1.5px] p-4 text-start transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-50 ${active ? "border-brand-600 bg-brand-50 shadow-soft" : "border-line bg-white hover:-translate-y-0.5 hover:border-brand-600/40 hover:shadow-soft"}`}>
                    <span className={`absolute end-4 top-4 flex h-5 w-5 items-center justify-center rounded-full border-2 ${active ? "border-brand-600" : "border-field"}`}>{active && <span className="h-2.5 w-2.5 rounded-full bg-brand-gradient" />}</span>
                    <span className="block pe-8 font-bold">{t(`reception.book.${title}`)}</span>
                    <span className="mt-1 block text-sm text-ink-muted">{disabled ? t("reception.book.onlyToday") : t(`reception.book.${hint}`)}</span>
                  </button>
                );
              })}
            </div>
          </Step>
        </Card>

        {/* Summary */}
        <Card className="space-y-4 p-5 xl:sticky xl:top-6">
          <h2 className="text-lg font-black">{t("reception.book.summary")}</h2>
          <dl className="divide-y divide-divider rounded-2xl bg-surface px-4">
            <Row label={t("reception.book.patient")}>{patient?.full_name || t("reception.book.notChosen")}</Row>
            <Row label={t("reception.book.doctor")}>{doctor?.full_name || t("reception.book.notChosen")}</Row>
            <Row label={t("reception.book.when")}>{whenText}</Row>
            <Row label={t("reception.book.room")}>{room || t("reception.book.notChosen")}</Row>
            <Row label={t("reception.book.token")}>{t("reception.book.tokenOnConfirm")}</Row>
          </dl>
          <p className="rounded-xl border border-dashed border-brand-600/40 bg-brand-50 px-3 py-2.5 text-xs text-brand-deep">{t("reception.book.qrNote")}</p>
          <div className="flex gap-3">
            <Button variant="secondary" fullWidth={false} onClick={reset}>{t("reception.book.clear")}</Button>
            <Button className="flex-1" disabled={!canConfirm} loading={busy} onClick={confirm}>{t("reception.book.confirm")}</Button>
          </div>
          <Link to="/receptionist/slots" className="block text-center text-sm font-bold text-brand-700 hover:underline">{t("reception.nav.slots")} →</Link>
        </Card>
      </div>
    </div>
  );
}
