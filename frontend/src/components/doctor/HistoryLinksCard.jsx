import { useState } from "react";

import { useLanguage } from "../../context/LanguageContext.jsx";
import { doctorPortalService } from "../../services/doctorPortalService.js";
import Alert from "../common/Alert.jsx";
import Button from "../common/Button.jsx";
import SummaryCard from "./SummaryCard.jsx";

/** Doctor decision support: past events that could be connected to a new complaint, each citing the exact record. Not a diagnosis. */
export default function HistoryLinksCard({ patientId }) {
  const { t } = useLanguage();
  const [complaint, setComplaint] = useState("");
  const [state, setState] = useState({ loading: false, error: false, result: null });

  const run = async () => {
    if (complaint.trim().length < 2 || !patientId) return;
    setState({ loading: true, error: false, result: null });
    try {
      setState({ loading: false, error: false, result: await doctorPortalService.getHistoryLinks(patientId, complaint.trim()) });
    } catch {
      setState({ loading: false, error: true, result: null });
    }
  };
  const { loading, error, result } = state;

  return (
    <SummaryCard accent title={t("doctor.history.title")} className="doctor-summary-screen-only">
      <p className="mb-3 text-sm text-ink-muted">{t("doctor.history.hint")}</p>
      <div className="flex flex-wrap items-center gap-3">
        <input
          type="text"
          value={complaint}
          maxLength={1000}
          onChange={(e) => setComplaint(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && run()}
          placeholder={t("doctor.history.placeholder")}
          aria-label={t("doctor.history.placeholder")}
          className="h-12 min-w-[14rem] flex-1 rounded-xl border border-line bg-white px-4 outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-700/20"
        />
        <Button className="h-12 !py-0 px-6" fullWidth={false} onClick={run} disabled={loading || complaint.trim().length < 2 || !patientId}>
          {loading ? t("doctor.history.analysing") : t("doctor.history.analyse")}
        </Button>
      </div>
      {error && <div className="mt-3"><Alert type="error">{t("doctor.history.error")}</Alert></div>}
      {result && (
        <div className="mt-4">
          {result.note && <p className="mb-2 text-sm text-ink-muted">{result.note}</p>}
          {!result.links.length ? (
            <p className="text-ink-muted">{t("doctor.history.none")}</p>
          ) : (
            <ul className="space-y-3">
              {result.links.map((l) => (
                <li key={l.event_id} className="rounded-xl border border-line bg-surface p-4">
                  <p className="font-bold">
                    {l.label} <span dir="ltr" className="ms-2 text-sm font-normal text-ink-muted">{l.date || t("doctor.history.noDate")}</span>
                    <span className="ms-2 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-800">{t(l.confidence === "unlikely" ? "doctor.history.unlikely" : "doctor.history.possible")}</span>
                  </p>
                  <p className="mt-1">{l.explanation}</p>
                  {l.timing === "late" && <p className="mt-1 text-sm text-amber-800">{t("doctor.history.late")}</p>}
                  <p className="mt-2 text-sm text-ink-muted">{t("doctor.history.record")} {l.evidence}</p>
                  {l.basis && <p className="text-sm text-ink-muted">{t("doctor.history.basis")} {l.basis}</p>}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-xs text-ink-muted">{result.disclaimer}</p>
        </div>
      )}
    </SummaryCard>
  );
}
