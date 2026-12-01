import { useEffect, useState } from "react";

import { useLanguage } from "../../context/LanguageContext.jsx";
import { doctorPortalService } from "../../services/doctorPortalService.js";

/**
 * State and API calls behind the diagnoses cards and the history summary card on the Medical history summary screen.
 * Same behaviour as the former side panel: diagnoses are saved per patient, the summary is created automatically when the
 * screen opens and whenever the format changes, and any diagnosis change marks it as out of date until "Regenerate".
 */
export default function useHistoryOverview(patientId) {
  const { t } = useLanguage();
  const [diagnoses, setDiagnoses] = useState([]);
  const [name, setName] = useState("");
  const [status, setStatus] = useState("active");
  const [format, setFormat] = useState("problem_based");
  const [summary, setSummary] = useState(null);
  const [stale, setStale] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [summaryError, setSummaryError] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    if (!patientId) return;
    doctorPortalService.getDiagnoses(patientId).then((r) => setDiagnoses(r.diagnoses || [])).catch(() => {});
  }, [patientId]);

  useEffect(() => {
    if (!patientId) return undefined;
    const controller = new AbortController();
    setGenerating(true); setSummaryError(false); setStale(false);
    doctorPortalService.createHistorySummary(patientId, format, controller.signal)
      .then((r) => { if (!controller.signal.aborted) { setSummary(r); setGenerating(false); } })
      .catch(() => { if (!controller.signal.aborted) { setSummaryError(true); setGenerating(false); } });
    return () => controller.abort();
  }, [patientId, format, refresh]);

  const guard = async (key, fn) => {
    setBusy(key); setError("");
    try { await fn(); } catch { setError(t("doctor.overview.error")); } finally { setBusy(""); }
  };
  const add = () => guard("add", async () => {
    const row = await doctorPortalService.addDiagnosis(patientId, { name: name.trim(), status });
    setDiagnoses((d) => [...d, row]); setName(""); setStale(true);
  });
  const toggle = (d) => guard("toggle", async () => {
    const row = await doctorPortalService.updateDiagnosis(patientId, d.id, { status: d.status === "active" ? "resolved" : "active" });
    setDiagnoses((all) => all.map((x) => (x.id === d.id ? row : x))); setStale(true);
  });
  const remove = (d) => guard("remove", async () => {
    await doctorPortalService.deleteDiagnosis(patientId, d.id);
    setDiagnoses((all) => all.filter((x) => x.id !== d.id)); setStale(true);
  });
  const regenerate = () => setRefresh((n) => n + 1);

  return {
    patientId, diagnoses, name, setName, status, setStatus, format, setFormat, summary, stale,
    generating, summaryError, busy, error, add, toggle, remove, regenerate,
  };
}
