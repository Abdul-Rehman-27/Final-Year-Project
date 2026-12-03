import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import Alert from "../../components/common/Alert.jsx";
import Avatar from "../../components/common/Avatar.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import Input from "../../components/common/Input.jsx";
import PageHeader from "../../components/common/PageHeader.jsx";
import { NAV_ICONS } from "../../components/layout/navIcons.jsx";
import PrescriptionDetail from "../../components/doctor/PrescriptionDetail.jsx";
import DoctorWritePrescription from "./DoctorWritePrescription.jsx";
import DoctorEditPrescription from "./DoctorEditPrescription.jsx";
import { errorText, LoadState, Status } from "../../components/doctor/DoctorCommon.jsx";
import { useDoctorContext } from "../../context/DoctorContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { printPrescription } from "../../components/doctor/print/PrintDocuments.jsx";
import { doctorPortalService } from "../../services/doctorPortalService.js";
import { formatDate } from "../../utils/datetime.js";
import { fill } from "../../utils/format.js";

const PAGE_SIZE = 25;

export default function DoctorPrescriptions() {
  const { t, lang } = useLanguage();
  const { hospital } = useDoctorContext();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get("rx");
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [listLoading, setListLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [listError, setListError] = useState(null);
  const [listRetry, setListRetry] = useState(0);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(null);
  const [detailRetry, setDetailRetry] = useState(0);
  // "Add prescription": pick a patient whose visit is in progress, then write the prescription inline.
  const [addOpen, setAddOpen] = useState(false);
  const [visits, setVisits] = useState(null);
  const [visitsError, setVisitsError] = useState(null);
  const [patientQuery, setPatientQuery] = useState("");
  const [chosenVisit, setChosenVisit] = useState(null);
  const [savedNote, setSavedNote] = useState(null);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => clearTimeout(timer);
  }, [query]);

  const clearSelectedId = () => {
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      next.delete("rx");
      return next;
    }, { replace: true });
  };

  const resetListing = () => {
    setRows([]);
    setTotal(0);
    setOffset(0);
    setListLoading(true);
    setListError(null);
  };

  useEffect(() => {
    let active = true;
    const append = offset > 0;
    setListError(null);
    setListLoading(!append);
    setLoadingMore(append);
    if (!append) {
      setRows([]);
      setTotal(0);
    }

    doctorPortalService.listPrescriptions({
      q: debouncedQuery,
      from,
      to,
      limit: PAGE_SIZE,
      offset,
    })
      .then((result) => {
        if (!active) return;
        setRows((current) => append ? [...current, ...result.items] : result.items);
        setTotal(result.total);
      })
      .catch((requestError) => { if (active) setListError(requestError); })
      .finally(() => {
        if (active) {
          setListLoading(false);
          setLoadingMore(false);
        }
      });

    return () => { active = false; };
  }, [debouncedQuery, from, to, offset, listRetry]);

  useEffect(() => {
    if (!selectedId && !listLoading && rows.length > 0) {
      setSearchParams((current) => {
        if (current.get("rx")) return current;
        const next = new URLSearchParams(current);
        next.set("rx", String(rows[0].id));
        return next;
      }, { replace: true });
    }
  }, [selectedId, listLoading, rows, setSearchParams]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      setDetailError(null);
      setDetailLoading(false);
      return undefined;
    }

    let active = true;
    setEditing(false);
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    doctorPortalService.getPrescription(selectedId)
      .then((result) => { if (active) setDetail(result); })
      .catch((requestError) => { if (active) setDetailError(requestError); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [selectedId, detailRetry]);

  useEffect(() => {
    if (!addOpen) return undefined;
    let active = true;
    setVisits(null);
    setVisitsError(null);
    doctorPortalService.getQueue()
      .then((result) => { if (active) setVisits((result.items || []).filter((item) => item.queue_state === "in_progress" || item.visit_status === "in_progress")); })
      .catch((requestError) => { if (active) setVisitsError(requestError); });
    return () => { active = false; };
  }, [addOpen]);

  const closeAdd = () => { setAddOpen(false); setChosenVisit(null); setPatientQuery(""); };
  const onRxSaved = (result) => {
    closeAdd();
    setSavedNote(fill(t("doctor.rx.saved"), { rx: result.rx_no }));
    setOffset(0);
    resetListing();
    setListRetry((value) => value + 1);
    setSearchParams((current) => { const next = new URLSearchParams(current); next.set("rx", String(result.id)); return next; }, { replace: true });
  };
  const onRxUpdated = (result) => {
    setEditing(false);
    setDetail(result);
    setSavedNote(fill(t("doctor.rx.updated"), { rx: result.rx_no }));
    setRows((current) => current.map((row) => row.id === result.id ? { ...row, duration_days: result.duration_days, status: result.status, items: result.items, instructions: result.instructions, updated_at: result.updated_at } : row));
  };
  const shownVisits = (visits || []).filter((v) => (v.patient_name || "").toLowerCase().includes(patientQuery.trim().toLowerCase()));

  const selectPrescription = (id) => {
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      next.set("rx", String(id));
      return next;
    });
  };

  const changeDate = (setter) => (event) => {
    setter(event.target.value);
    resetListing();
    clearSelectedId();
  };

  const clearFilters = () => {
    setQuery("");
    setDebouncedQuery("");
    setFrom("");
    setTo("");
    resetListing();
    clearSelectedId();
  };

  const retryList = () => {
    setOffset(0);
    setListRetry((value) => value + 1);
  };
  const print = (prescription) => printPrescription(prescription, hospital);

  return (
    <>
      <PageHeader icon={NAV_ICONS.prescriptions} title={t("doctor.prescriptions.title")} subtitle={t("doctor.prescriptions.subtitle")} />

      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Button fullWidth={false} onClick={() => { setSavedNote(null); addOpen ? closeAdd() : setAddOpen(true); }}>+ {t("doctor.prescriptions.add")}</Button>
        {savedNote && <Alert type="success">{savedNote}</Alert>}
      </div>

      {addOpen && (
        <Card className="mb-5 min-w-0 space-y-4 p-5">
          <div>
            <h2 className="text-xl font-black">{t("doctor.prescriptions.addTitle")}</h2>
            {!chosenVisit && <p className="text-sm text-ink-muted">{t("doctor.prescriptions.addHint")}</p>}
          </div>
          {chosenVisit ? (
            <DoctorWritePrescription embedded appointmentId={chosenVisit.id} onSaved={onRxSaved} onCancel={() => setChosenVisit(null)} />
          ) : visitsError ? (
            <Alert>{t("doctor.prescriptions.loadFailed")}</Alert>
          ) : visits === null ? (
            <p className="animate-pulse text-ink-muted">{t("common.loading")}</p>
          ) : visits.length === 0 ? (
            <p className="text-ink-muted">{t("doctor.prescriptions.noActive")}</p>
          ) : (
            <>
              <div className="max-w-[340px]">
                <Input id="rx-patient-search" aria-label={t("doctor.prescriptions.searchPatient")} placeholder={t("doctor.prescriptions.searchPatient")} value={patientQuery} onChange={(event) => setPatientQuery(event.target.value)} />
              </div>
              {shownVisits.length === 0 ? <p className="text-ink-muted">{t("doctor.prescriptions.noMatch")}</p> : (
                <ul className="divide-y divide-line">
                  {shownVisits.map((v) => (
                    <li key={v.id} className="flex min-w-0 items-center gap-3 py-3">
                      <Avatar name={v.patient_name} />
                      <span className="min-w-0 flex-1">
                        <b className="block truncate">{v.patient_name}</b>
                        <small className="block text-ink-muted">{t("doctor.prescriptions.token")} <bdi dir="ltr">{v.token_no || "—"}</bdi></small>
                      </span>
                      <Button size="sm" fullWidth={false} onClick={() => setChosenVisit(v)}>{t("doctor.prescriptions.continue")}</Button>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </Card>
      )}

      <div className="mb-5 flex flex-wrap items-end gap-3">
        <div className="w-full max-w-[340px]">
          <Input
            id="rx-search"
            aria-label={t("doctor.prescriptions.search")}
            placeholder={t("doctor.prescriptions.search")}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
                resetListing();
              clearSelectedId();
            }}
          />
        </div>
        <label className="flex items-center gap-2 text-sm font-semibold text-ink-muted">
          <span>{t("doctor.common.from")}</span>
          <input type="date" aria-label={t("doctor.common.from")} value={from} onChange={changeDate(setFrom)} className="rounded-xl border border-line bg-white p-3 text-ink" />
        </label>
        <label className="flex items-center gap-2 text-sm font-semibold text-ink-muted">
          <span>{t("doctor.common.to")}</span>
          <input type="date" aria-label={t("doctor.common.to")} value={to} onChange={changeDate(setTo)} className="rounded-xl border border-line bg-white p-3 text-ink" />
        </label>
        <Button variant="secondary" fullWidth={false} onClick={clearFilters}>{t("doctor.common.clear")}</Button>
      </div>

      <LoadState loading={listLoading} error={listError} onRetry={retryList}>
        <div className="grid min-w-0 gap-5 lg:grid-cols-[minmax(280px,1fr)_minmax(0,2fr)]">
          <Card className="min-w-0 space-y-2 p-3">
            {rows.length ? rows.map((row) => {
              const selected = String(row.id) === selectedId;
              return (
                <button
                  key={row.id}
                  type="button"
                  aria-current={selected ? "true" : undefined}
                  onClick={() => selectPrescription(row.id)}
                  className={`flex w-full min-w-0 items-center gap-3 rounded-xl p-3 text-start ${selected ? "bg-brand-tint" : "hover:bg-brand-50"}`}
                >
                  <Avatar name={row.patient_name} />
                  <span className="min-w-0 flex-1">
                    <b className="block" dir="ltr">{row.rx_no}</b>
                    <small className="block text-ink-muted">{row.patient_name} · {formatDate(row.issued_on, lang, hospital?.timezone)}{row.updated_at ? ` · ${fill(t("doctor.prescriptions.edited"), { when: formatDate(row.updated_at, lang, hospital?.timezone) })}` : ""}</small>
                  </span>
                  <Status value={row.status} />
                </button>
              );
            }) : (
              <p className="p-5 text-ink-muted">{t("doctor.prescriptions.noResults")}</p>
            )}
            {rows.length < total && (
              <Button variant="secondary" fullWidth={false} loading={loadingMore} onClick={() => setOffset(rows.length)}>
                {t("doctor.prescriptions.loadMore")}
              </Button>
            )}
          </Card>

          {selectedId && (
            detailLoading ? (
              <Card className="p-5 text-ink-muted">{t("common.loading")}</Card>
            ) : detailError?.code === "NOT_FOUND" ? (
              <Card className="space-y-3 p-5">
                <Alert>{t("doctor.common.pageUnavailable")}</Alert>
                <Link to="/doctor/prescriptions" className="font-bold text-brand-700">← {t("doctor.prescriptions.title")}</Link>
              </Card>
            ) : detailError ? (
              <Card className="space-y-3 p-5">
                <Alert>{errorText(t, detailError)}</Alert>
                <Button fullWidth={false} onClick={() => setDetailRetry((value) => value + 1)}>{t("doctor.tryAgain")}</Button>
              </Card>
            ) : detail ? (
              editing ? (
                <DoctorEditPrescription detail={detail} onSaved={onRxUpdated} onCancel={() => setEditing(false)} />
              ) : (
                <PrescriptionDetail detail={detail} onPrint={print} onEdit={() => { setSavedNote(null); setEditing(true); }} />
              )
            ) : null
          )}
        </div>
      </LoadState>
    </>
  );
}
