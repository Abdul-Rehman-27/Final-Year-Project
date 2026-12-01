import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import Alert from "../../components/common/Alert.jsx";
import Button from "../../components/common/Button.jsx";
import LanguageSwitch from "../../components/common/LanguageSwitch.jsx";
import SummaryCard from "../../components/doctor/SummaryCard.jsx";
import HistoryLinksCard from "../../components/doctor/HistoryLinksCard.jsx";
import { DiagnosesCard, HistorySummaryCard, PreviousDiagnosesCard } from "../../components/doctor/HistoryOverviewCards.jsx";
import useHistoryOverview from "../../components/doctor/useHistoryOverview.js";
import AllergyEditor from "../../components/doctor/AllergyEditor.jsx";
import LabReportModal from "../../components/doctor/LabReportModal.jsx";
import { allergyCardState, reportCardRule, summaryPhase } from "../../utils/allergyRules.js";
import { LoadState } from "../../components/doctor/DoctorCommon.jsx";
import { useDoctorContext } from "../../context/DoctorContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { doctorPortalService } from "../../services/doctorPortalService.js";
import { formatShort } from "../../utils/datetime.js";
import { fill } from "../../utils/format.js";
import "./doctor-summary-print.css";

const NOT_DOCUMENTED = "Not documented in the provided records";
const MORE_FIELDS = [
  ["patient_overview", "patientOverview"],
  ["medical_history", "medicalHistory"],
  ["surgical_history", "surgicalHistory"],
  ["family_history", "familyHistory"],
  ["social_history", "socialHistory"],
  ["assessment_and_plan", "assessmentPlan"],
];

function formatDayMonth(iso, lang, timeZone, includeWeekday = false) {
  const parts = new Intl.DateTimeFormat(lang === "ur" ? "ur-PK-u-nu-latn" : "en-GB", {
    timeZone: timeZone || "Asia/Karachi",
    ...(includeWeekday ? { weekday: "short" } : {}),
    day: "numeric",
    month: "short",
  }).formatToParts(new Date(iso));
  const value = (type) => parts.find((part) => part.type === type)?.value || "";
  return `${includeWeekday ? `${value("weekday")} ` : ""}${value("day")} ${value("month")}`;
}

function statusLabel(status, t) {
  const key = `doctor.status.appt.${status}`;
  return t(key) === key ? status : t(key);
}

const GOOD_STATUS = new Set(["completed", "confirmed", "booked", "scheduled"]);

function initialsOf(name) {
  return (name || "").split(/\s+/).filter(Boolean).slice(0, 2).map((part) => Array.from(part)[0]).join("").toUpperCase() || "—";
}

function fieldContent(value, t) {
  if (!value || value === NOT_DOCUMENTED) {
    return <span className="text-ink-muted">{t("doctor.summary.noData")}</span>;
  }
  return <p className="whitespace-pre-line">{value}</p>;
}

export default function DoctorSummary() {
  const { appointmentId, patientId: routePatientId } = useParams();
  const queueRoute = Boolean(appointmentId);
  const { t, lang } = useLanguage();
  const { hospital } = useDoctorContext();
  const [appointment, setAppointment] = useState(null);
  const [base, setBase] = useState(null);
  const [summary, setSummary] = useState(null);
  const [pageError, setPageError] = useState(null);
  const [summaryError, setSummaryError] = useState(null);
  const [pageLoading, setPageLoading] = useState(true);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [loadAttempt, setLoadAttempt] = useState(0);
  // Allergies and report cards load from their own fast endpoints, so they stay visible if the AI summary is slow or fails.
  const [allergyData, setAllergyData] = useState(null);
  const [allergyError, setAllergyError] = useState(null);
  const [cards, setCards] = useState(null);
  const [cardsError, setCardsError] = useState(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [viewReport, setViewReport] = useState({ report: null, loading: false, error: null, open: false });
  const [elapsed, setElapsed] = useState(0);
  const abortRef = useRef(null);
  const currentPatientId = queueRoute ? appointment?.patient?.id : routePatientId;
  const overview = useHistoryOverview(currentPatientId);

  useEffect(() => {
    if (!summaryLoading) return undefined;
    const start = Date.now();
    setElapsed(0);
    const timer = setInterval(() => setElapsed(Date.now() - start), 1000);
    return () => clearInterval(timer);
  }, [summaryLoading]);
  useEffect(() => () => abortRef.current?.abort(), []);

  const requestSummary = useCallback(async (targetPatientId, targetAppointmentId, isCurrent = () => true) => {
    if (isCurrent()) {
      setSummary(null);
      setSummaryError(null);
      setSummaryLoading(true);
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const result = await doctorPortalService.createSummary(targetPatientId, targetAppointmentId, controller.signal);
      if (isCurrent()) setSummary(result);
    } catch (error) {
      if (!isCurrent()) return;
      setSummaryError(controller.signal.aborted ? Object.assign(new Error("CANCELLED"), { code: "CANCELLED" }) : error);
    } finally {
      if (isCurrent()) setSummaryLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    setPageLoading(true);
    setPageError(null);
    setAppointment(null);
    setBase(null);
    setSummary(null);
    setSummaryError(null);
    setSummaryLoading(true);

    const load = async () => {
      try {
        let linkedAppointment = null;
        if (queueRoute) {
          linkedAppointment = await doctorPortalService.getAppointment(appointmentId);
          if (!active) return;
          setAppointment(linkedAppointment);
        }

        const targetPatientId = queueRoute ? linkedAppointment?.patient?.id : routePatientId;
        if (!targetPatientId) {
          throw Object.assign(new Error("NOT_FOUND"), { code: "NOT_FOUND", status: 404 });
        }

        const targetAppointmentId = queueRoute ? appointmentId : undefined;
        setAllergyData(null); setAllergyError(null); setCards(null); setCardsError(null);
        doctorPortalService.getAllergies(targetPatientId).then((d) => active && setAllergyData(d)).catch((e) => active && setAllergyError(e));
        doctorPortalService.getReportCards(targetPatientId).then((d) => active && setCards(d.items)).catch((e) => active && setCardsError(e));
        const summaryRequest = requestSummary(targetPatientId, targetAppointmentId, () => active);
        const summaryBase = await doctorPortalService.getSummaryBase(targetPatientId, targetAppointmentId);
        if (!active) return;
        setBase(summaryBase);
        setPageLoading(false);
        await summaryRequest;
      } catch (error) {
        if (active) {
          setPageError(error);
          setPageLoading(false);
          setSummaryLoading(false);
        }
      }
    };

    load();
    return () => { active = false; };
  }, [appointmentId, loadAttempt, queueRoute, requestSummary, routePatientId]);

  const retrySummary = () => {
    const targetPatientId = queueRoute ? appointment?.patient?.id : routePatientId;
    if (targetPatientId) requestSummary(targetPatientId, queueRoute ? appointmentId : undefined);
  };
  const cancelSummary = () => abortRef.current?.abort();
  const openReport = async (card) => {
    setViewReport({ report: null, loading: true, error: null, open: true });
    try { setViewReport({ report: await doctorPortalService.getLabReport(card.id), loading: false, error: null, open: true }); }
    catch (error) { setViewReport({ report: null, loading: false, error, open: true }); }
  };
  const retryPage = () => setLoadAttempt((attempt) => attempt + 1);

  if (pageError?.code === "NOT_FOUND") {
    return (
      <div className="space-y-3 pt-6">
        <Alert>{t("doctor.common.pageUnavailable")}</Alert>
        <Link
          to={queueRoute ? "/doctor/queue" : "/doctor/patients"}
          className="inline-block font-bold text-brand-700"
        >
          ← {queueRoute
            ? fill(t("doctor.summary.crumbAppointment"), { token: appointment?.token_no || "" })
            : t("doctor.summary.crumbProfile")}
        </Link>
      </div>
    );
  }
  if (pageLoading || pageError) {
    return <LoadState loading={pageLoading} error={pageError} onRetry={retryPage}>{null}</LoadState>;
  }
  if (!base) return null;

  const snapshot = base.snapshot;
  const targetPatient = appointment?.patient;
  const genderValue = snapshot.gender || targetPatient?.gender || "—";
  const genderKey = genderValue.toLowerCase();
  const gender = ["male", "female", "other"].includes(genderKey)
    ? t(`doctor.gender.${genderKey}`)
    : genderValue;
  const age = snapshot.age == null ? "—" : `${snapshot.age} ${t("doctor.summary.yearsShort")}`;
  const summaryValue = (key) => summary?.fields?.[key] || NOT_DOCUMENTED;
  const complaint = summaryValue("chief_complaint");
  const complaintItems = complaint.split(/[\n;]/).map((item) => item.trim()).filter(Boolean);
  const complaintIsList = /[\n;]/.test(complaint) && complaintItems.length > 1;
  const crumbs = queueRoute
    ? fill(t("doctor.summary.crumbAppointment"), { token: appointment?.token_no || "—" })
    : t("doctor.summary.crumbProfile");
  const backTo = queueRoute ? `/doctor/queue/${appointmentId}` : `/doctor/patients/${routePatientId}`;
  const lastVisit = snapshot.last_visit;
  const hospitalName = hospital?.name || t("brand");
  const phase = summaryPhase({ loading: summaryLoading, elapsedMs: elapsed, error: summaryError });
  const lastVisitText = lastVisit
    ? fill(t("doctor.summary.lastVisit"), {
        date: formatDayMonth(lastVisit.starts_at, lang, hospital?.timezone, true),
        department: lastVisit.department || "—",
      })
    : t("doctor.summary.noPrevious");
  const medsValue = summaryValue("medications");
  const medItems = medsValue === NOT_DOCUMENTED
    ? []
    : medsValue.split("\n").map((item) => item.replace(/^[-•*]\s*/, "").trim()).filter(Boolean);

  return (
    <div className="doctor-summary-page">
      <header className="doctor-summary-print-header" aria-hidden="true">
        <div className="doctor-summary-print-brand">
          <span className="doctor-summary-print-mark">+</span>
          <strong>{hospitalName}</strong>
        </div>
        <div className="doctor-summary-print-contact">
          <p>{hospital?.address || "[HOSPITAL ADDRESS]"}</p>
          <p>{hospital?.phone || "[PHONE]"}</p>
          <p>{hospital?.email || "[EMAIL]"}</p>
        </div>
      </header>

      <div className="space-y-5">
        <div className="doctor-summary-screen-only flex items-center justify-between gap-3">
          <Link to={backTo} className="font-bold text-brand-700 hover:underline">← {crumbs}</Link>
          <div className="hidden lg:block"><LanguageSwitch /></div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-4">
            <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-full bg-brand-700 text-xl font-bold text-white" aria-hidden="true">
              {initialsOf(snapshot.name)}
            </div>
            <div className="min-w-0">
              <p className="text-xs font-bold uppercase tracking-[.08em] text-ink-muted">{t("doctor.summary.title")}</p>
              <h1 className="text-3xl font-black leading-tight">{snapshot.name}</h1>
              <p className="mt-1 text-ink-muted">{age} · {gender} · {lastVisitText}</p>
            </div>
          </div>
          <Button className="doctor-summary-screen-only" variant="secondary" fullWidth={false} onClick={() => window.print()}>
            {t("doctor.summary.print")}
          </Button>
        </div>

        {summary && (
          <div className="doctor-summary-screen-notice">
            <div className="rounded-xl border border-dashed border-brand-600 bg-brand-50 px-4 py-2.5 text-sm font-semibold text-brand-800">
              {fill(t("doctor.summary.auto"), {
                date: formatShort(summary.created_at, lang, hospital?.timezone),
              })}
            </div>
          </div>
        )}

        <section className="doctor-summary-card flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-amber-300 bg-amber-50 px-5 py-3.5" aria-label={t("doctor.summary.allergies")}>
          <span className="text-xs font-bold uppercase tracking-[.08em] text-amber-900">{t("doctor.summary.allergies")}</span>
          {allergyError ? <Alert>{t("doctor.allergy.loadFailed")}</Alert> : !allergyData ? (
            <span className="animate-pulse text-ink-muted">{t("common.loading")}</span>
          ) : (() => {
            const state = allergyCardState(allergyData);
            const last = allergyData.items.slice().sort((x, y) => Date.parse(y.last_changed_at) - Date.parse(x.last_changed_at))[0];
            return (
              <>
                {state === "rows" && (
                  <ul className="flex flex-wrap gap-x-8 gap-y-1">
                    {allergyData.items.map((row) => (
                      <li key={row.id} className="flex flex-wrap items-center gap-2">
                        <span className="text-lg font-bold">{row.substance}</span>
                        {row.severity && <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-bold text-amber-900">{t(`doctor.allergy.severities.${row.severity}`)}</span>}
                        {row.reaction && <span className="text-amber-950/80">{row.reaction}</span>}
                      </li>
                    ))}
                  </ul>
                )}
                {state === "none" && (
                  <>
                    <span className="text-lg font-bold">{t("doctor.allergy.noKnown")}</span>
                    <span className="text-ink-muted">{fill(t("doctor.allergy.noKnownConfirmed"), { who: allergyData.status?.confirmed_by_name || "—", date: formatShort(allergyData.status?.confirmed_at, lang, hospital?.timezone) })}</span>
                  </>
                )}
                {state === "notRecorded" && (
                  <>
                    <span className="text-lg font-bold">{t("doctor.common.notRecorded")}</span>
                    <span className="text-ink-muted">{t("doctor.common.askPatient")}</span>
                  </>
                )}
                <Button className="doctor-summary-screen-only ms-auto" variant="secondary" size="sm" fullWidth={false} onClick={() => setEditorOpen(true)}>{t("doctor.allergy.edit")}</Button>
                {state === "rows" && last && <p className="w-full text-xs text-ink-muted">{fill(t("doctor.allergy.lastChanged"), { who: last.last_changed_by_name || "—", date: formatShort(last.last_changed_at, lang, hospital?.timezone) })}</p>}
              </>
            );
          })()}
        </section>

        <div className="doctor-summary-grid doctor-summary-grid--single grid gap-5 lg:grid-cols-3">
          <DiagnosesCard ov={overview} />
          <PreviousDiagnosesCard ov={overview} />
          <SummaryCard accent title={t("doctor.summary.medicines")} count={summary ? medItems.length : undefined}>
            {!summary ? (
              <p className={summaryLoading ? "animate-pulse text-ink-muted" : "text-ink-muted"}>
                {summaryLoading ? t("doctor.summaryState.preparing") : t("doctor.summary.noData")}
              </p>
            ) : medItems.length ? (
              <ul className="space-y-2.5">
                {medItems.map((item, index) => (
                  <li key={`${index}-${item}`} className="rounded-xl bg-surface px-4 py-3 font-semibold">{item}</li>
                ))}
              </ul>
            ) : fieldContent(medsValue, t)}
          </SummaryCard>
        </div>

        <div className="doctor-summary-grid doctor-summary-grid--single grid gap-5 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] lg:items-start">
          <HistorySummaryCard ov={overview} />
          <SummaryCard title={t("doctor.summary.past")}>
            {base.past_appointments.length ? (
              <ul className="divide-y divide-line">
                {base.past_appointments.map((item, index) => (
                  <li key={`${item.starts_at}-${index}`} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <p className="font-bold">{item.doctor_name}</p>
                      <p className="text-sm text-ink-muted">{item.department || "—"}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2.5">
                      <span className="text-sm text-ink-muted">{formatDayMonth(item.starts_at, lang, hospital?.timezone)}</span>
                      <span className={`rounded-full px-2.5 py-1 text-xs font-bold ${GOOD_STATUS.has(item.status) ? "bg-brand-tint text-brand-deep" : "bg-slate-200 text-slate-700"}`}>
                        {statusLabel(item.status, t)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-ink-muted">{t("doctor.summary.noPrevious")}</p>
            )}
          </SummaryCard>
        </div>

        <div className="doctor-summary-grid grid gap-5 md:grid-cols-2">
          {(phase === "timeout" || phase === "unavailable") && (
            <div className="doctor-summary-ai-error md:col-span-2">
              <Alert>{summaryError?.code === "CANCELLED" ? t("doctor.summaryState.cancelled") : phase === "timeout" ? t("doctor.summaryState.timeout") : t("doctor.summary.failure")}</Alert>
              <Button className="mt-3" fullWidth={false} onClick={retrySummary}>{t("doctor.summaryState.retry")}</Button>
            </div>
          )}
          {(phase === "preparing" || phase === "slow") && (
            <SummaryCard title={t("doctor.summary.complaint")}>
              <p className="animate-pulse text-ink-muted">{t("doctor.summaryState.preparing")}</p>
              {phase === "slow" && <p className="mt-2 text-ink-muted">{t("doctor.summaryState.slow")}</p>}
              <Button className="doctor-summary-screen-only mt-3" variant="secondary" fullWidth={false} onClick={cancelSummary}>{t("doctor.summaryState.cancel")}</Button>
            </SummaryCard>
          )}
          {summary && (
            <>
              <SummaryCard title={t("doctor.summary.complaint")}>
                {complaintIsList ? (
                  <ul className="divide-y divide-line">
                    {complaintItems.map((item, index) => (
                      <li key={`${index}-${item}`} className="py-2 first:pt-0 last:pb-0">{item}</li>
                    ))}
                  </ul>
                ) : fieldContent(complaint, t)}
              </SummaryCard>
              <SummaryCard title={t("doctor.summary.results")}>
                {fieldContent(summaryValue("vitals_and_results"), t)}
              </SummaryCard>
            </>
          )}
        </div>

        <SummaryCard title={t("doctor.reports.title")}>
          {cardsError ? <Alert>{t("doctor.reports.loadFailed")}</Alert> : !cards ? (
            <p className="animate-pulse text-ink-muted">{t("common.loading")}</p>
          ) : cards.length === 0 ? <p className="text-ink-muted">{t("doctor.reports.none")}</p> : (
            <ul className="divide-y divide-line">
              {cards.map((card) => {
                const rule = reportCardRule(card);
                return (
                  <li key={card.id} className="flex flex-wrap items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <p className="font-bold"><span dir="ltr">{card.report_no}</span> · {card.test_name}</p>
                      {rule === "text" && <p className="whitespace-pre-line text-ink-muted">{[card.findings, card.impression, card.comments].filter((v) => v && v.trim()).join("\n") || (card.results || []).map((r) => [r.test, r.result, r.unit].filter(Boolean).join(" ")).join(", ")}</p>}
                      {rule === "imageOnly" && <p className="text-ink-muted">{t("doctor.reports.imageOnly")}</p>}
                      {rule === "nothing" && <p className="text-ink-muted">{t("doctor.reports.nothing")}</p>}
                    </div>
                    {rule !== "nothing" && <Button className="doctor-summary-screen-only" variant="secondary" fullWidth={false} onClick={() => openReport(card)}>{t("doctor.reports.view")}</Button>}
                  </li>
                );
              })}
            </ul>
          )}
        </SummaryCard>

        {summary && (
          <details className="doctor-summary-more rounded-2xl border border-line bg-white p-5 shadow-sm">
            <summary className="cursor-pointer font-bold">{t("doctor.summary.more")}</summary>
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              {MORE_FIELDS.map(([key, label]) => (
                <section key={key}>
                  <h3 className="text-xs font-bold uppercase tracking-[.08em] text-brand-700">
                    {t(`doctor.summary.${label}`)}
                  </h3>
                  <div className="mt-1 whitespace-pre-line">
                    {fieldContent(summaryValue(key), t)}
                  </div>
                </section>
              ))}
            </div>
          </details>
        )}

        <HistoryLinksCard patientId={currentPatientId} />

        <div className="doctor-summary-screen-only flex flex-wrap gap-3">
          <Link to={backTo}>
            <Button variant="secondary" fullWidth={false}>← {t(queueRoute ? "doctor.summary.backAppointment" : "doctor.summary.backProfile")}</Button>
          </Link>
          {queueRoute && (appointment?.visit_status === "in_progress" ? (
            <Link to={`/doctor/queue/${appointmentId}/prescription/new`}>
              <Button fullWidth={false}>{t("doctor.summary.writeRx")}</Button>
            </Link>
          ) : (
            <Button fullWidth={false} disabled>{t("doctor.summary.writeRx")}</Button>
          ))}
        </div>
      </div>

      <AllergyEditor
        open={editorOpen}
        patientId={currentPatientId}
        data={allergyData}
        timeZone={hospital?.timezone}
        onChanged={setAllergyData}
        onClose={() => setEditorOpen(false)}
      />
      {viewReport.open && (
        <LabReportModal
          report={viewReport.report}
          loading={viewReport.loading}
          error={viewReport.error}
          onClose={() => setViewReport({ report: null, loading: false, error: null, open: false })}
          onRetry={() => {}}
        />
      )}
    </div>
  );
}
