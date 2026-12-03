import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Badge from "../../components/common/Badge.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import Modal from "../../components/common/Modal.jsx";
import PageHeader from "../../components/common/PageHeader.jsx";
import { NAV_ICONS } from "../../components/layout/navIcons.jsx";
import AllergyEditor from "../../components/doctor/AllergyEditor.jsx";
import FollowupPanel from "../../components/doctor/FollowupPanel.jsx";
import PrescriptionDetail from "../../components/doctor/PrescriptionDetail.jsx";
import { LoadState, Status } from "../../components/doctor/DoctorCommon.jsx";
import { useDoctorContext } from "../../context/DoctorContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { doctorPortalService } from "../../services/doctorPortalService.js";
import { printPatientProfile } from "../../components/doctor/print/PrintDocuments.jsx";
import { allergyCardState } from "../../utils/allergyRules.js";
import { formatDate, formatShort } from "../../utils/datetime.js";
import { fill } from "../../utils/format.js";

function appointmentVisitStatus(appointment) {
  if (["completed", "incomplete", "in_progress"].includes(appointment.visit_status)) return appointment.visit_status;
  return appointment.status;
}

function appointmentFootnote(appointment, t) {
  if (appointment.status === "cancelled") return t("doctor.profile.cancelled");
  if (appointment.status === "completed" || appointment.visit_status === "completed") return t("doctor.profile.visitDone");
  if (appointment.status === "pending") return t("doctor.profile.awaiting");
  if (appointment.status === "confirmed") {
    return <>{t("doctor.profile.token")} <b dir="ltr">{appointment.token_no || "—"}</b> · <b dir="ltr">{appointment.booking_no || "—"}</b></>;
  }
  return null;
}

export default function DoctorPatientProfile() {
  const { patientId } = useParams();
  const { t, lang } = useLanguage();
  const { hospital, profile: doctor } = useDoctorContext();
  const [patient, setPatient] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [retry, setRetry] = useState(0);
  const [selectedPrescription, setSelectedPrescription] = useState(null);
  // Allergies load from their own endpoint so the profile shows even if this call fails.
  const [allergyData, setAllergyData] = useState(null);
  const [allergyError, setAllergyError] = useState(null);
  const [editorOpen, setEditorOpen] = useState(false);

  useEffect(() => {
    let active = true;
    setAllergyData(null);
    setAllergyError(null);
    setEditorOpen(false);
    doctorPortalService.getAllergies(patientId)
      .then((result) => { if (active) setAllergyData(result); })
      .catch((requestError) => { if (active) setAllergyError(requestError); });
    return () => { active = false; };
  }, [patientId, retry]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    setPatient(null);
    setSelectedPrescription(null);
    doctorPortalService.getPatientProfile(patientId)
      .then((result) => { if (active) setPatient(result); })
      .catch((requestError) => { if (active) setError(requestError); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [patientId, retry]);

  const retryLoad = () => setRetry((value) => value + 1);
  // Quiet refresh (no loading screen) so the follow-up panel keeps its message.
  const refreshPatient = () => doctorPortalService.getPatientProfile(patientId).then(setPatient).catch(() => {});

  // Only this doctor's own visits can carry a prescription or a follow-up.
  const ownVisits = useMemo(() => (patient?.appointments || []).filter((a) => doctor?.id != null && String(a.doctor_id) === String(doctor.id)), [patient, doctor]);
  const inProgressVisit = ownVisits.find((a) => a.visit_status === "in_progress") || null;
  const linkableVisits = useMemo(() => {
    const now = Date.now();
    const ok = ownVisits.filter((a) => ["confirmed", "completed"].includes(a.status));
    const past = ok.filter((a) => Date.parse(a.starts_at) <= now).sort((a, b) => Date.parse(b.starts_at) - Date.parse(a.starts_at));
    const future = ok.filter((a) => Date.parse(a.starts_at) > now).sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
    return [...past, ...future];
  }, [ownVisits]);
  const [followupVisitId, setFollowupVisitId] = useState("");
  const followupVisit = linkableVisits.find((a) => String(a.id) === String(followupVisitId)) || linkableVisits[0] || null;
  const isLive = import.meta.env.VITE_DOCTOR_API_MODE === "live";
  const selectedDetail = useMemo(() => selectedPrescription && patient ? ({
    ...selectedPrescription,
    doctor: { name: selectedPrescription.doctor_name, department: null },
    patient: { name: patient.full_name, age: patient.age ?? null, gender: patient.gender ?? null },
    appointment: null,
  }) : null, [selectedPrescription, patient]);

  const genderKey = patient?.gender?.toLowerCase();
  const gender = genderKey && ["male", "female", "other"].includes(genderKey)
    ? t(`doctor.gender.${genderKey}`)
    : patient?.gender || "—";
  const age = patient?.age == null ? "—" : `${patient.age} ${t("doctor.appointment.yearsShort")}`;
  const summary = patient ? `/doctor/patients/${patient.id}/summary` : "/doctor/patients";

  return <>
    <Link to="/doctor/patients" className="mb-2 inline-block font-bold text-brand-700">
      <span dir="ltr" aria-hidden="true">← </span>{t("doctor.profile.backPatients")}
    </Link>
    <PageHeader icon={NAV_ICONS.patients} title={t("doctor.profile.title")} subtitle={t("doctor.profile.subtitle")} />

    {error?.code === "NOT_FOUND" ? (
      <div className="space-y-3"><Alert>{t("doctor.notFound")}</Alert><Link to="/doctor/patients" className="inline-block font-bold text-brand-700"><span dir="ltr" aria-hidden="true">← </span>{t("doctor.profile.backPatients")}</Link></div>
    ) : <LoadState loading={loading} error={error} onRetry={retryLoad}>
      {patient && <>
        <Card className="mb-5 flex flex-col items-start gap-4 p-5 sm:flex-row sm:items-center sm:p-6">
          <Avatar name={patient.full_name} size="md" />
          <div className="min-w-0 flex-1">
            <h2 className="text-2xl font-black">{patient.full_name}</h2>
            <p className="break-words text-ink-muted"><span dir="ltr">{age} · {gender} · {patient.email || "—"}</span></p>
          </div>
          <div className="flex w-full flex-wrap gap-2 sm:w-auto sm:justify-end">
            <Link to={summary}><Button variant="secondary" fullWidth={false}>{t("doctor.profile.history")}</Button></Link>
            {inProgressVisit ? (
              <Link to={`/doctor/queue/${inProgressVisit.id}/prescription/new`}><Button variant="secondary" fullWidth={false}>{t("doctor.profile.writeRx")}</Button></Link>
            ) : (
              <Button variant="secondary" fullWidth={false} disabled title={t("doctor.profile.rxNeedsInProgress")}>{t("doctor.profile.writeRx")}</Button>
            )}
            <Button fullWidth={false} onClick={() => printPatientProfile(patient, doctor, hospital)}>{t("doctor.profile.print")}</Button>
          </div>
        </Card>

        <Card className="mb-5 min-w-0 p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-black">{t("doctor.summary.allergies")}</h2>
            <Button size="sm" variant="secondary" fullWidth={false} disabled={!allergyData} onClick={() => setEditorOpen(true)}>{t("doctor.allergy.edit")}</Button>
          </div>
          {allergyError ? <Alert>{t("doctor.allergy.loadFailed")}</Alert> : !allergyData ? (
            <p className="animate-pulse text-ink-muted">{t("common.loading")}</p>
          ) : (() => {
            const state = allergyCardState(allergyData);
            if (state === "rows") return (
              <ul className="divide-y divide-line">
                {allergyData.items.map((row) => (
                  <li key={row.id} className="py-2 first:pt-0 last:pb-0" dir="auto">
                    <span className="font-bold">{row.substance}</span>
                    {row.severity && <span> · {t(`doctor.allergy.severities.${row.severity}`)}</span>}
                    {row.reaction && <span className="text-ink-muted"> · {row.reaction}</span>}
                  </li>
                ))}
              </ul>
            );
            if (state === "none") return <>
              <p className="font-bold">{t("doctor.allergy.noKnown")}</p>
              <p className="mt-1 text-ink-muted">{fill(t("doctor.allergy.noKnownConfirmed"), { who: allergyData.status?.confirmed_by_name || "—", date: formatShort(allergyData.status?.confirmed_at, lang, hospital?.timezone) })}</p>
            </>;
            return <>
              <p className="font-bold">{t("doctor.common.notRecorded")}</p>
              <p className="mt-1 text-ink-muted">{t("doctor.common.askPatient")}</p>
            </>;
          })()}
        </Card>

        <div className="grid min-w-0 gap-5 lg:grid-cols-[minmax(280px,1fr)_minmax(0,2fr)]">
          <Card className="min-w-0 p-5">
            <h2 className="mb-3 text-xl font-black">{t("doctor.profile.prescriptions")}</h2>
            {patient.prescriptions?.length ? patient.prescriptions.map((prescription) => <div key={prescription.id} className="flex min-w-0 items-center gap-2 border-b border-line py-3 last:border-0">
              <div className="min-w-0 flex-1">
                <b dir="ltr">{prescription.rx_no}</b>
                <p className="break-words text-sm text-ink-muted"><span dir="ltr">{formatDate(prescription.issued_on, lang, hospital?.timezone)}</span> · {prescription.doctor_name}</p>
              </div>
              <Status value={prescription.status} />
              <Button size="sm" variant="secondary" fullWidth={false} onClick={() => setSelectedPrescription(prescription)}>{t("doctor.profile.view")}</Button>
            </div>) : <p className="text-ink-muted">{t("doctor.profile.noPrescriptions")}</p>}
          </Card>

          <Card className="min-w-0 p-5">
            <h2 className="mb-3 text-xl font-black">{t("doctor.profile.appointments")}</h2>
            {patient.appointments?.length ? <div className="grid min-w-0 gap-3 sm:grid-cols-2">{patient.appointments.map((appointment) => {
              const footnote = appointmentFootnote(appointment, t);
              return <article key={appointment.id} className="min-w-0 rounded-2xl border border-line p-4">
                <div className="flex min-w-0 items-center gap-3">
                  <Avatar name={appointment.doctor_name} />
                  <div className="min-w-0">
                    <b className="block truncate">{appointment.doctor_name}</b>
                    <p className="break-words text-sm text-ink-muted">{appointment.department || t("doctor.common.notAvailable")} · <span dir="ltr">{formatShort(appointment.starts_at, lang, hospital?.timezone)}</span></p>
                  </div>
                </div>
                <div className="mt-3"><Status value={appointmentVisitStatus(appointment)} /></div>
                {footnote && <p className="mt-2 break-words text-sm text-ink-muted" dir="auto">{footnote}</p>}
              </article>;
            })}</div> : <p className="text-ink-muted">{t("doctor.profile.noAppointments")}</p>}
          </Card>
        </div>

        {isLive && (followupVisit ? (
          <div className="mt-5">
            {linkableVisits.length > 1 && (
              <label className="mb-2 flex flex-wrap items-center gap-2 text-sm font-semibold text-ink-muted">
                <span>{t("doctor.profile.followupVisit")}</span>
                <select value={followupVisit.id} onChange={(e) => setFollowupVisitId(e.target.value)} className="rounded-xl border border-line bg-white p-2 text-ink">
                  {linkableVisits.map((a) => <option key={a.id} value={a.id}>{a.booking_no} · {formatShort(a.starts_at, lang, hospital?.timezone)}</option>)}
                </select>
              </label>
            )}
            <FollowupPanel key={followupVisit.id} appointment={followupVisit} timezone={hospital?.timezone} onChanged={refreshPatient} />
          </div>
        ) : (
          <Card className="mt-5 p-5"><p className="text-ink-muted">{t("doctor.profile.noLinkableVisit")}</p></Card>
        ))}

        {Array.isArray(patient.followups) && (
          <Card className="mt-5 min-w-0 p-5">
            <h2 className="mb-3 text-xl font-black">{t("doctor.followupHistory.title")}</h2>
            {patient.followups.length ? <ul className="divide-y divide-line">{patient.followups.map((f) => {
              const isRec = f.kind === "recommendation";
              const when = (iso) => <span dir="ltr">{formatShort(iso, lang, hospital?.timezone)}</span>;
              return <li key={`${f.kind}-${f.id}`} className="min-w-0 py-3">
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <b>{t(isRec ? "doctor.followupHistory.recommendation" : "doctor.followupHistory.appointment")}</b>
                  {isRec && <Badge tone={f.status === "accepted" ? "success" : f.status === "pending" ? "warning" : f.status === "declined" ? "danger" : "neutral"}>{t(`doctor.followup.status.${f.status}`)}</Badge>}
                  <Badge tone="neutral">{t(`doctor.followupHistory.sources.${f.booking_source}`)}</Badge>
                </div>
                <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
                  <div><dt className="inline text-ink-muted">{t("doctor.followupHistory.doctor")}: </dt><dd className="inline">{f.doctor_name}</dd></div>
                  <div><dt className="inline text-ink-muted">{t("doctor.followupHistory.originalVisit")}: </dt><dd className="inline">{f.source_starts_at ? <>{f.source_booking_no} · {when(f.source_starts_at)}</> : "—"}</dd></div>
                  <div><dt className="inline text-ink-muted">{t(isRec ? "doctor.followupHistory.recommendedOn" : "doctor.followupHistory.bookedOn")}: </dt><dd className="inline">{when(f.created_at)}</dd></div>
                  {isRec && <div><dt className="inline text-ink-muted">{t("doctor.followupHistory.suggested")}: </dt><dd className="inline">{when(f.suggested_starts_at)}</dd></div>}
                  <div><dt className="inline text-ink-muted">{t("doctor.followupHistory.actual")}: </dt><dd className="inline">{f.appointment_id ? <>{when(f.appointment_starts_at)} · {t(`doctor.followupHistory.apptStatus.${f.appointment_status}`)}</> : t("doctor.followupHistory.notBooked")}</dd></div>
                </dl>
                {f.note && <p className="mt-1 text-sm text-ink-muted" dir="auto">{f.note}</p>}
              </li>;
            })}</ul> : <p className="text-ink-muted">{t("doctor.followupHistory.none")}</p>}
          </Card>
        )}
      </>}
    </LoadState>}

    <AllergyEditor
      open={editorOpen}
      patientId={patientId}
      data={allergyData}
      timeZone={hospital?.timezone}
      onChanged={setAllergyData}
      onClose={() => setEditorOpen(false)}
    />

    <Modal open={!!selectedDetail} title={selectedDetail?.rx_no || t("doctor.profile.prescriptions")} onClose={() => setSelectedPrescription(null)}>
      {selectedDetail && <PrescriptionDetail detail={selectedDetail} showActions={false} durationText={`${selectedDetail.duration_days} ${t("doctor.profile.days")}`} />}
    </Modal>
  </>;
}
