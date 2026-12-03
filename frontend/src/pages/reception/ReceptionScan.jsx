import { useCallback, useRef, useState } from "react";

const SOURCE_KEY = "reception.scanSource";
const loadSource = () => { try { return localStorage.getItem(SOURCE_KEY) === "phone" ? "phone" : "webcam"; } catch { return "webcam"; } };
import Alert from "../../components/common/Alert.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import PhoneScannerPanel from "../../components/reception/PhoneScannerPanel.jsx";
import QrScanner from "../../components/reception/QrScanner.jsx";
import { ICONS, Pill, RESULT_TONE, RxHeader, fill, timeOf } from "../../components/reception/ReceptionCommon.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePolling from "../../hooks/usePolling.js";
import { receptionErrorText, receptionService } from "../../services/receptionService.js";
import { formatWeekdayDate } from "../../utils/datetime.js";

const PANEL = { green: "border-brand-600/40 bg-brand-50", amber: "border-amber-300 bg-amber-50", red: "border-red-200 bg-red-50" };
const ICON = { green: "bg-brand-gradient text-white shadow-glow", amber: "bg-amber-500 text-white", red: "bg-red-600 text-white" };
const CHECK = "M5 12l5 5 9-10";
const BANG = "M12 7v6m0 4h.01";
const CROSS = "M7 7l10 10M17 7L7 17";

function Detail({ label, children }) {
  return <div className="flex items-baseline justify-between gap-4 border-b border-divider py-2.5 last:border-0"><dt className="text-sm text-ink-muted">{label}</dt><dd className="text-end text-sm font-bold">{children}</dd></div>;
}

function Result({ outcome, t, lang, onPick, picking, onNext }) {
  const { result, appointment: a, candidates } = outcome;
  const tone = RESULT_TONE[result];
  const when = a && formatWeekdayDate(a.starts_at, lang);
  let text = t(`reception.scan.resultText.${result}`);
  if (result === "checked_in") text = a.queue_position ? fill(t("reception.scan.resultText.checked_in"), { n: a.queue_position }) : t("reception.scan.resultText.checked_in_nopos");
  if (result === "already_checked_in") text = fill(text, { time: timeOf(a.checked_in_at) });
  if (result === "not_today") text = fill(text, { date: when });
  return (
    <section aria-live="polite" className={`animate-scale-in rounded-2xl border p-5 shadow-soft ${PANEL[tone]}`}>
      <div className="flex items-start gap-3">
        <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-full ${ICON[tone]} ${result === "checked_in" ? "animate-pulse-ring" : ""}`}><svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={result === "checked_in" ? CHECK : result === "already_checked_in" || result === "ambiguous" ? BANG : CROSS} /></svg></span>
        <div className="min-w-0 flex-1"><h2 className="text-lg font-black">{t(`reception.scan.resultTitle.${result}`)}</h2><p className="text-sm text-ink-muted">{text}</p></div>
        {a?.token_no && result !== "ambiguous" && <p className="bg-brand-gradient bg-clip-text text-4xl font-black tabular-nums text-transparent">{a.token_no}</p>}
      </div>
      {outcome.tokenChanged && <p className="mt-3 rounded-lg bg-amber-100 px-3 py-2 text-xs font-bold text-amber-900">{t("reception.scan.tokenChanged")}</p>}
      {a && result !== "ambiguous" && (
        <dl className="mt-4 rounded-xl bg-white/70 px-4">
          <Detail label={t("reception.scan.fields.patient")}>{a.patient.full_name}{a.patient.age != null ? ` · ${a.patient.age} y` : ""}</Detail>
          <Detail label={t("reception.scan.fields.doctor")}>{a.doctor.full_name}{a.doctor.department ? ` · ${a.doctor.department}` : ""}</Detail>
          <Detail label={t("reception.scan.fields.scheduled")}>{when} · {timeOf(a.starts_at)}</Detail>
          {a.room_label && <Detail label={t("reception.scan.fields.room")}>{a.room_label}</Detail>}
          {a.checked_in_at && <Detail label={t("reception.scan.fields.checkedInAt")}>{timeOf(a.checked_in_at)}</Detail>}
        </dl>
      )}
      {result === "ambiguous" && (
        <ul className="mt-4 space-y-2">
          {candidates.map((c) => (
            <li key={c.id} className="flex items-center gap-3 rounded-xl bg-white/80 px-4 py-3">
              <div className="min-w-0 flex-1"><p className="truncate font-bold">{c.patient.full_name} · {c.token_no}</p><p className="truncate text-xs text-ink-muted">{c.doctor.full_name} · {timeOf(c.starts_at)}</p></div>
              <Button fullWidth={false} size="sm" loading={picking === c.id} onClick={() => onPick(c.id)}>{t("reception.scan.pick")}</Button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-4 flex gap-3">
        {a?.token_no && result !== "ambiguous" && a.status !== "cancelled" ? <a href={`/receptionist/print/token?id=${a.id}`} target="_blank" rel="noreferrer" className="inline-flex flex-1 items-center justify-center rounded-xl border border-line bg-white px-4 py-3 text-sm font-bold shadow-sm transition-all hover:-translate-y-0.5 hover:bg-brand-50">{t("reception.scan.printToken")}</a> : <span className="flex-1" />}
        <Button className="flex-1" onClick={onNext}>{t("reception.scan.scanNext")}</Button>
      </div>
    </section>
  );
}

export default function ReceptionScan() {
  const { t, lang } = useLanguage();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(null);
  const [outcome, setOutcome] = useState(null);
  const [error, setError] = useState("");
  const [source, setSource] = useState(loadSource);   // webcam | phone
  const input = useRef(null);
  const recent = usePolling(useCallback(() => receptionService.getScans(10), []), 15000);
  const busyRef = useRef(false);

  const submit = useCallback(async (code, method) => {
    const text = code.trim();
    if (!text || busyRef.current) return;
    busyRef.current = true; setBusy(true); setError("");
    try {
      const res = await receptionService.scan(text, method);
      setOutcome({ ...res, tokenChanged: res.token_changed });
      if (res.result === "checked_in") setValue("");
    } catch (err) {
      setError(receptionErrorText(t, err));
    } finally {
      busyRef.current = false; setBusy(false);
      recent.refresh();
    }
  }, [t, recent]);

  const pick = async (id) => {
    setPicking(id); setError("");
    try {
      const card = await receptionService.checkIn(id, "manual");
      setOutcome({ result: "checked_in", appointment: card }); setValue("");
    } catch (err) {
      setError(receptionErrorText(t, err));
    } finally {
      setPicking(null); recent.refresh();
    }
  };
  const chooseSource = (v) => { setSource(v); try { localStorage.setItem(SOURCE_KEY, v); } catch { /* storage blocked: not remembered */ } };
  const next = () => { setOutcome(null); setError(""); setValue(""); input.current?.focus(); };

  return (
    <div className="pt-2">
      <RxHeader icon={ICONS.scan} title={t("reception.scan.title")} subtitle={t("reception.scan.subtitle")} />
      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Card className="p-5">
          <div role="tablist" aria-label={t("reception.phone.source")} className="mb-4 inline-flex rounded-xl border border-line bg-surface p-1 shadow-soft">
            {[["webcam", t("reception.phone.sourceWebcam")], ["phone", t("reception.phone.sourcePhone")]].map(([v, label]) => (
              <button key={v} type="button" role="tab" aria-selected={source === v} onClick={() => chooseSource(v)} className={`rounded-lg px-4 py-2 text-sm font-bold transition-all duration-300 ${source === v ? "bg-brand-gradient text-white shadow-glow" : "text-ink-muted hover:text-brand-700"}`}>{label}</button>
            ))}
          </div>
          {source === "phone" ? <PhoneScannerPanel onCode={(text) => submit(text, "qr")} paused={busy} /> : <QrScanner onCode={(text) => submit(text, "qr")} paused={busy} />}
          <form className="mt-5 border-t border-divider pt-4" onSubmit={(e) => { e.preventDefault(); submit(value, "manual"); }}>
            <label htmlFor="manual-code" className="text-[11px] font-bold uppercase tracking-[.08em] text-ink-muted">{t("reception.scan.manual")}</label>
            <div className="mt-1 flex gap-3">
              <input id="manual-code" ref={input} value={value} onChange={(e) => setValue(e.target.value)} maxLength={200} autoComplete="off" autoCapitalize="characters" dir="ltr" placeholder={t("reception.scan.placeholder")} className="min-w-0 flex-1 rounded-xl border border-field bg-white px-4 py-3 text-base shadow-sm outline-none transition-all hover:border-brand-600/40 focus:border-brand-700 focus:shadow-[0_0_0_4px_rgba(15,118,110,0.12)]" />
              <Button type="submit" fullWidth={false} loading={busy} disabled={!value.trim()}>{t("reception.scan.checkIn")}</Button>
            </div>
          </form>
        </Card>

        <div className="space-y-5">
          {error && <Alert>{error}</Alert>}
          {outcome ? <Result key={outcome.scan?.id || outcome.appointment?.id} outcome={outcome} t={t} lang={lang} onPick={pick} picking={picking} onNext={next} /> : (
            <section className="flex flex-col items-center rounded-2xl border border-dashed border-brand-600/30 bg-gradient-to-br from-brand-50 to-white p-8 text-center">
              <span className="relative mb-3 flex h-16 w-16 items-center justify-center rounded-2xl bg-white text-brand-700 shadow-soft [&>svg]:h-8 [&>svg]:w-8">
                <span aria-hidden="true" className="absolute inset-0 animate-ping rounded-2xl bg-brand-200/40" />
                {ICONS.scan}
              </span>
              <h2 className="font-black">{t("reception.scan.idleTitle")}</h2><p className="mt-1 text-sm text-ink-muted">{t("reception.scan.idleText")}</p>
            </section>
          )}
          <Card className="p-5">
            <h2 className="mb-2 text-lg font-black">{t("reception.scan.recent")}</h2>
            {!recent.data?.items?.length ? <p className="text-sm text-ink-muted">{t("reception.scan.recentEmpty")}</p> : (
              <ul className="divide-y divide-divider">
                {recent.data.items.map((s) => (
                  <li key={s.id} className="flex items-center gap-3 py-2.5">
                    <span className="w-12 shrink-0 rounded-lg bg-surface py-1 text-center text-xs font-bold tabular-nums text-ink-muted">{timeOf(s.at)}</span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-bold">{s.patient_name || t("reception.scan.unknownCode")}</p>
                      <p className="truncate text-xs text-ink-muted">{s.patient_name ? `${s.token_no} · ${s.doctor_name}` : t("reception.scan.notCityToken")}</p>
                    </div>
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
