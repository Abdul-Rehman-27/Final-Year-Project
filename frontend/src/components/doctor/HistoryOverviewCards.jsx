import { useEffect, useMemo, useState } from "react";

import { useLanguage } from "../../context/LanguageContext.jsx";
import Alert from "../common/Alert.jsx";
import Button from "../common/Button.jsx";
import { parseSummary, splitName } from "../../utils/historySummaryParse.js";
import SummaryCard from "./SummaryCard.jsx";

const FORMATS = ["problem_based", "timeline", "narrative", "sections"];
const field = "h-11 rounded-xl border border-line bg-white px-3 outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-700/20";
const linkBtn = "rounded-md px-1 text-sm font-bold text-brand-700 hover:underline disabled:cursor-not-allowed disabled:opacity-60";

function monthYear(iso, lang) {
  if (!iso) return "";
  const date = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(lang === "ur" ? "ur-PK-u-nu-latn" : "en-GB", { month: "short", year: "numeric" }).format(date);
}

function DiagnosisRow({ d, ov }) {
  const { t, lang } = useLanguage();
  const active = d.status === "active";
  const meta = [monthYear(d.noted_on, lang), d.note].filter(Boolean).join(" · ");
  return (
    <li className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
      <span className={`mt-2 h-2.5 w-2.5 shrink-0 rounded-full ${active ? "bg-brand-700" : "bg-slate-400"}`} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-bold">{d.name}</p>
        {meta && <p className="mt-0.5 text-sm text-ink-muted">{meta}</p>}
        <div className="mt-1 flex flex-wrap gap-x-3">
          <button type="button" className={linkBtn} disabled={!!ov.busy} onClick={() => ov.toggle(d)}>
            {t(active ? "doctor.overview.markResolved" : "doctor.overview.markActive")}
          </button>
          <button type="button" className={linkBtn} disabled={!!ov.busy} onClick={() => ov.remove(d)}>{t("doctor.overview.remove")}</button>
        </div>
      </div>
      <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${active ? "bg-brand-tint text-brand-deep" : "bg-slate-200 text-slate-700"}`}>
        {t(`doctor.overview.${d.status}`)}
      </span>
    </li>
  );
}

/** Active diagnoses typed by the doctor, plus the form to add one (any status). Screen only. */
export function DiagnosesCard({ ov }) {
  const { t } = useLanguage();
  const rows = ov.diagnoses.filter((d) => d.status === "active");
  return (
    <SummaryCard accent title={t("doctor.overview.diagnoses")} count={rows.length} className="doctor-summary-screen-only">
      <div className="flex h-full flex-col gap-4">
        {!rows.length ? <p className="text-ink-muted">{t("doctor.overview.noActive")}</p> : (
          <ul className="divide-y divide-line">{rows.map((d) => <DiagnosisRow key={d.id} d={d} ov={ov} />)}</ul>
        )}
        <div className="mt-auto space-y-2.5">
          <input
            className={`${field} w-full`}
            value={ov.name}
            maxLength={200}
            onChange={(e) => ov.setName(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ov.name.trim().length > 1 && ov.add()}
            placeholder={t("doctor.overview.diagnosisPlaceholder")}
            aria-label={t("doctor.overview.diagnosisPlaceholder")}
          />
          <div className="flex gap-2.5">
            <select className={`${field} min-w-0 flex-1`} value={ov.status} onChange={(e) => ov.setStatus(e.target.value)} aria-label={t("doctor.overview.status")}>
              <option value="active">{t("doctor.overview.active")}</option>
              <option value="resolved">{t("doctor.overview.resolved")}</option>
            </select>
            <Button className="flex-1 !py-2.5" fullWidth={false} onClick={ov.add} disabled={!ov.patientId || ov.name.trim().length < 2 || !!ov.busy}>
              {t("doctor.overview.addDiagnosis")}
            </Button>
          </div>
          {ov.error && <Alert type="error">{ov.error}</Alert>}
        </div>
      </div>
    </SummaryCard>
  );
}

/** Resolved diagnoses. Screen only. */
export function PreviousDiagnosesCard({ ov }) {
  const { t } = useLanguage();
  const rows = ov.diagnoses.filter((d) => d.status !== "active");
  return (
    <SummaryCard accent title={t("doctor.overview.previousDiagnoses")} count={rows.length} className="doctor-summary-screen-only">
      {!rows.length ? <p className="text-ink-muted">{t("doctor.overview.noPrevious")}</p> : (
        <ul className="divide-y divide-line">{rows.map((d) => <DiagnosisRow key={d.id} d={d} ov={ov} />)}</ul>
      )}
    </SummaryCard>
  );
}

const chipBase = "inline-block rounded-full border px-3.5 py-1.5 text-[15px] font-bold";
const chipTeal = `${chipBase} border-transparent bg-brand-tint text-brand-deep`;
const chipAmber = `${chipBase} border-transparent bg-amber-100 text-amber-900`;
const chipMissing = "inline-block rounded-full border border-dashed border-slate-400 bg-white px-3.5 py-1.5 text-[15px] font-medium text-ink-muted";

function fullDate(iso, lang) {
  const date = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(lang === "ur" ? "ur-PK-u-nu-latn" : "en-GB", { day: "numeric", month: "short", year: "numeric" }).format(date);
}

function statusTone(status) {
  const s = status.toLowerCase();
  if (/resolved|inactive|stopped|completed|cured/.test(s)) return "bg-slate-200 text-slate-700";
  if (/not documented|unknown/.test(s)) return "border border-dashed border-slate-400 bg-white text-ink-muted";
  return "bg-brand-tint text-brand-deep";
}

/** One labelled row of the redesigned summary: label column (170px on wide screens) and the content beside it. */
function SummaryRow({ label, children, flat = false }) {
  return (
    <div className="grid items-start gap-2 border-t border-line py-4 sm:grid-cols-[170px_1fr] sm:gap-4">
      <div className={`pt-1.5 text-xs font-bold tracking-[.08em] ${flat ? "text-ink" : "uppercase text-brand-deep"}`}>{label}</div>
      <div className="flex min-w-0 flex-wrap items-center gap-2 text-base leading-relaxed">{children}</div>
    </div>
  );
}

function RowContent({ row }) {
  const { t } = useLanguage();
  const items = row.items;
  switch (row.kind) {
    case "chips": return items.map((i, n) => <span key={n} className={chipTeal}>{i}</span>);
    case "allergy": return items.map((i, n) => {
      const { name, detail } = splitName(i);
      return <span key={n} className="inline-flex flex-wrap items-center gap-2"><span className={chipAmber}>{name}</span>{detail && <span className="text-ink-muted">{detail}</span>}</span>;
    });
    case "meds": return items.map((i, n) => {
      const { name, detail } = splitName(i);
      return <span key={n} className="inline-flex basis-full flex-wrap items-center gap-2"><span className={chipTeal}>{name}</span>{detail && <span>{detail}</span>}</span>;
    });
    case "problem": {
      const { treatment, status } = items[0];
      return (
        <>
          <span className="min-w-0 flex-1">{treatment || <span className="text-ink-muted">{t("doctor.overview.rows.notDocumented")}</span>}</span>
          {status && <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${statusTone(status)}`}>{status}</span>}
        </>
      );
    }
    case "event": return <span className="min-w-0 flex-1">{items[0]}</span>;
    case "text": return <div className="basis-full space-y-3">{items.map((p, n) => <p key={n} className="whitespace-pre-wrap">{p}</p>)}</div>;
    default: return <ul className="basis-full space-y-1.5">{items.map((i, n) => <li key={n}>{i}</li>)}</ul>;
  }
}

/** The summary body: labelled rows built from the generated text, for every format. */
function SummaryBody({ ov }) {
  const { t, lang } = useLanguage();
  const parsed = useMemo(() => parseSummary(ov.summary?.text, ov.format), [ov.summary, ov.format]);
  const active = ov.diagnoses.filter((d) => d.status === "active");
  const label = (row) => (row.labelKey ? t(`doctor.overview.${row.labelKey}`) : row.label);
  return (
    <div>
      {active.length > 0 && (
        <SummaryRow label={t("doctor.overview.rows.activeDiagnoses")}>
          {active.map((d) => <span key={d.id} className={chipTeal}>{d.name}</span>)}
        </SummaryRow>
      )}
      {parsed.rows.filter((r) => !(r.key === "diagnoses" && active.length)).map((row) => (
        row.kind === "event"
          ? <SummaryRow key={row.key} label={fullDate(row.date, lang)} flat><RowContent row={row} /></SummaryRow>
          : row.kind === "problem"
            ? <SummaryRow key={row.key} label={row.label} flat><RowContent row={row} /></SummaryRow>
            : <SummaryRow key={row.key} label={label(row)}><RowContent row={row} /></SummaryRow>
      ))}
      {parsed.missing.length > 0 && (
        <SummaryRow label={t("doctor.overview.rows.notDocumentedTitle")}>
          {parsed.missing.map((m) => <span key={m.key} className={chipMissing}>{t(`doctor.overview.${m.labelKey}`)}</span>)}
        </SummaryRow>
      )}
    </div>
  );
}

/**
 * Whole-record summary in the chosen format, shown as labelled rows (redesign). Can be collapsed to its title bar or
 * maximized over the screen (Esc restores). Created automatically when the screen opens and whenever the format changes. Screen only.
 */
export function HistorySummaryCard({ ov }) {
  const { t } = useLanguage();
  const [view, setView] = useState("normal"); // normal | min | max
  useEffect(() => {
    if (view !== "max") return undefined;
    const onKey = (e) => e.key === "Escape" && setView("normal");
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [view]);

  const shell = view === "max"
    ? "fixed inset-4 z-50 overflow-y-auto rounded-2xl border border-line border-t-4 border-t-brand-700 bg-white p-6 shadow-2xl"
    : "rounded-2xl border border-line border-t-4 border-t-brand-700 bg-white px-5 py-5 shadow-sm sm:px-7 sm:py-6";
  const iconBtn = "inline-flex h-10 w-10 items-center justify-center rounded-[10px] border border-line bg-white text-sm font-bold hover:bg-surface";

  return (
    <>
      {view === "max" && <div className="fixed inset-0 z-40 bg-black/40" onClick={() => setView("normal")} aria-hidden="true" />}
      <section className={`doctor-summary-screen-only ${shell}`} aria-label={t("doctor.overview.title")}>
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="basis-full text-lg font-bold sm:basis-0 sm:flex-1 sm:whitespace-nowrap">{t("doctor.overview.title")}</h2>
          {view !== "min" && (
            <>
              <select className={`${field} h-10 w-48 max-w-full text-sm font-medium`} value={ov.format} onChange={(e) => ov.setFormat(e.target.value)} aria-label={t("doctor.overview.format")}>
                {FORMATS.map((f) => <option key={f} value={f}>{t(`doctor.overview.formats.${f}`)}</option>)}
              </select>
              <Button variant="primary" className="!rounded-[10px] !px-[18px] !py-2 !text-sm" fullWidth={false} onClick={ov.regenerate} disabled={!ov.patientId || ov.generating}>
                {t("doctor.overview.regenerate")}
              </Button>
            </>
          )}
          <button type="button" className={iconBtn} onClick={() => setView(view === "min" ? "normal" : "min")} aria-label={t(view === "min" ? "doctor.overview.restore" : "doctor.overview.minimize")}>
            {view === "min" ? "▢" : "–"}
          </button>
          <button type="button" className={iconBtn} onClick={() => setView(view === "max" ? "normal" : "max")} aria-label={t(view === "max" ? "doctor.overview.restore" : "doctor.overview.maximize")}>
            {view === "max" ? "✕" : "⤢"}
          </button>
        </div>

        {view !== "min" && (
          <div className="mt-3">
            {ov.stale && !ov.generating && <p className="mb-3 text-sm text-amber-800">{t("doctor.overview.stale")}</p>}
            {ov.generating && <p className="animate-pulse border-t border-line py-4 text-ink-muted">{t("doctor.overview.preparing")}</p>}
            {ov.summaryError && !ov.generating && <Alert type="error">{t("doctor.overview.errorSummary")}</Alert>}
            {ov.summary && !ov.generating && (
              <>
                <SummaryBody ov={ov} />
                {ov.summary.truncated && <p className="mb-2 text-sm text-amber-800">{t("doctor.overview.truncated")}</p>}
                <p className="border-t border-line pt-3.5 text-[13px] text-ink-muted">{t("doctor.overview.disclaimer")}</p>
              </>
            )}
          </div>
        )}
      </section>
    </>
  );
}
