import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import Alert from "../../components/common/Alert.jsx";
import Button from "../../components/common/Button.jsx";
import PageHeader from "../../components/common/PageHeader.jsx";
import SummaryCard from "../../components/doctor/SummaryCard.jsx";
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
  const titleSubtitle = fill(t("doctor.summary.subtitle"), {
    name: snapshot.name,
    age,
    gender,
  });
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

      <Link to={backTo} className="doctor-summary-screen-only mb-2 inline-block font-bold text-brand-700">
        ← {crumbs}
      </Link>
      <PageHeader showLanguage title={t("doctor.summary.title")} subtitle={titleSubtitle} />

      {summary && (
        <div className="doctor-summary-screen-notice mb-5">
          <div className="rounded-xl border border-dashed border-brand-600 bg-brand-50 px-4 py-3 font-semibold text-brand-800">
            {fill(t("doctor.summary.auto"), {
              date: formatShort(summary.created_at, lang, hospital?.timezone),
            })}
          </div>
        </div>
      )}

      <div className="doctor-summary-grid grid gap-5 lg:grid-cols-3">
        <SummaryCard title={t("doctor.summary.snapshot")}>
          <p className="text-xl font-black">{snapshot.name}</p>
          <p className="text-ink-muted">{age} · {gender}</p>
          <p className="mt-4">
            {lastVisit
              ? fill(t("doctor.summary.lastVisit"), {
                  date: formatDayMonth(lastVisit.starts_at, lang, hospital?.timezone, true),
                  department: lastVisit.department || "—",
                })
              : t("doctor.summary.noPrevious")}
          </p>
        </SummaryCard>

        <SummaryCard title={t("doctor.summary.allergies")} warning>
          {allergyError ? <Alert>{t("doctor.allergy.loadFailed")}</Alert> : !allergyData ? (
            <p className="animate-pulse text-ink-muted">{t("common.loading")}</p>
          ) : (() => {
            const state = allergyCardState(allergyData);
            const last = allergyData.items.slice().sort((x, y) => Date.parse(y.last_changed_at) - Date.parse(x.last_changed_at))[0];
            return (
              <>
                {state === "rows" && (
                  <ul className="divide-y divide-line">
                    {allergyData.items.map((row) => (
                      <li key={row.id} className="py-2 first:pt-0 last:pb-0">
                        <span className="font-bold">{row.substance}</span>
                        {row.severity && <span> · {t(`doctor.allergy.severities.${row.severity}`)}</span>}
                        {row.reaction && <span className="text-ink-muted"> · {row.reaction}</span>}
                      </li>
                    ))}
                  </ul>
                )}
                {state === "none" && (
                  <>
                    <p className="font-bold">{t("doctor.allergy.noKnown")}</p>
                    <p className="mt-1 text-ink-muted">{fill(t("doctor.allergy.noKnownConfirmed"), { who: allergyData.status?.confirmed_by_name || "—", date: formatShort(allergyData.status?.confirmed_at, lang, hospital?.timezone) })}</p>
                  </>
                )}
                {state === "notRecorded" && (
                  <>
                    <p className="font-bold">{t("doctor.common.notRecorded")}</p>
                    <p className="mt-1 text-ink-muted">{t("doctor.common.askPatient")}</p>
                  </>
                )}
                {state === "rows" && last && <p className="mt-2 text-xs text-ink-muted">{fill(t("doctor.allergy.lastChanged"), { who: last.last_changed_by_name || "—", date: formatShort(last.last_changed_at, lang, hospital?.timezone) })}</p>}
                <Button className="doctor-summary-screen-only mt-3" variant="secondary" fullWidth={false} onClick={() => setEditorOpen(true)}>{t("doctor.allergy.edit")}</Button>
              </>
            );
          })()}
        </SummaryCard>

        {(() => {
          const phase = summaryPhase({ loading: summaryLoading, elapsedMs: elapsed, error: summaryError });
          if (phase === "timeout" || phase === "unavailable") {
            const cancelled = summaryError?.code === "CANCELLED";
            return (
              <div className="doctor-summary-ai-error lg:col-span-1">
                <Alert>{cancelled ? t("doctor.summaryState.cancelled") : phase === "timeout" ? t("doctor.summaryState.timeout") : t("doctor.summary.failure")}</Alert>
                <Button className="mt-3" fullWidth={false} onClick={retrySummary}>{t("doctor.summaryState.retry")}</Button>
              </div>
            );
          }
          if (phase === "preparing" || phase === "slow") {
            return (
              <div className="lg:col-span-1">
                <SummaryCard title={t("doctor.summary.complaint")}>
                  <p className="animate-pulse text-ink-muted">{t("doctor.summaryState.preparing")}</p>
                  {phase === "slow" && <p className="mt-2 text-ink-muted">{t("doctor.summaryState.slow")}</p>}
                  <Button className="doctor-summary-screen-only mt-3" variant="secondary" fullWidth={false} onClick={cancelSummary}>{t("doctor.summaryState.cancel")}</Button>
                </SummaryCard>
              </div>
            );
          }
          return null;
        })()}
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

            <SummaryCard title={t("doctor.summary.medicines")}>
              {fieldContent(summaryValue("medications"), t)}
            </SummaryCard>
            <SummaryCard title={t("doctor.summary.results")}>
              {fieldContent(summaryValue("vitals_and_results"), t)}
            </SummaryCard>
          </>
        )}

        <SummaryCard title={t("doctor.reports.title")} className="lg:col-span-3">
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

        <SummaryCard title={t("doctor.summary.past")}>
          {base.past_appointments.length ? (
            <ul className="divide-y divide-line">
              {base.past_appointments.map((item, index) => (
                <li key={`${item.starts_at}-${index}`} className="py-2 first:pt-0 last:pb-0">
                  {fill(t("doctor.summary.pastAppointment"), {
                    doctor: item.doctor_name,
                    department: item.department || "—",
                    date: formatDayMonth(item.starts_at, lang, hospital?.timezone),
                    status: statusLabel(item.status, t),
                  })}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-ink-muted">{t("doctor.summary.noPrevious")}</p>
          )}
        </SummaryCard>
      </div>

      {summary && (
        <details className="doctor-summary-more mt-5 rounded-2xl border border-line bg-white p-5">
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

      <AllergyEditor
        open={editorOpen}
        patientId={queueRoute ? appointment?.patient?.id : routePatientId}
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

      <div className="doctor-summary-screen-only mt-5 flex flex-wrap gap-3">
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
        <Button className="ms-auto" variant="secondary" fullWidth={false} onClick={() => window.print()}>
          {t("doctor.summary.print")}
        </Button>
      </div>
    </div>
  );
}
