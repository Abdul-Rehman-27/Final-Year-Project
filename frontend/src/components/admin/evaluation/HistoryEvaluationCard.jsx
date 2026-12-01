import { useEffect, useState } from "react";

import { useLanguage } from "../../../context/LanguageContext.jsx";
import { evaluationService } from "../../../services/evaluationService.js";
import Alert from "../../common/Alert.jsx";
import Button from "../../common/Button.jsx";
import Card from "../../common/Card.jsx";

const MODES = ["llm", "rag", "rag_kg"];
const field = "rounded-xl border border-line bg-white px-4 py-3 outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-700/20";
const pct = (v) => (v == null ? "-" : v.toFixed(3));

/** Benchmark tab > "Relevant history": annotate cases (patient + complaint + truly relevant events) and compare plain LLM, LLM + retrieval, LLM + retrieval + knowledge table. */
export default function HistoryEvaluationCard({ patients, models }) {
  const { t } = useLanguage();
  const [cases, setCases] = useState([]);
  const [patientId, setPatientId] = useState("");
  const [complaint, setComplaint] = useState("");
  const [events, setEvents] = useState([]);
  const [relevant, setRelevant] = useState([]);
  const [provider, setProvider] = useState("groq");
  const [model, setModel] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => { evaluationService.listHistoryCases().then(setCases).catch(() => {}); }, []);
  useEffect(() => {
    const key = models[provider]?.length ? provider : ["groq", "ollama"].find((k) => models[k]?.length);
    if (key && key !== provider) setProvider(key);
    if (!(models[provider] || []).includes(model)) setModel((models[provider] || [])[0] || "");
  }, [models, provider, model]);

  const guard = async (name, fn) => {
    setBusy(name); setError("");
    try { await fn(); } catch { setError(t("admin.evaluation.historyBench.error")); } finally { setBusy(""); }
  };
  const loadTimeline = (id) => {
    setPatientId(id); setEvents([]); setRelevant([]);
    if (id) guard("timeline", async () => setEvents((await evaluationService.historyTimeline(id)).events));
  };
  const save = () => guard("save", async () => {
    const row = await evaluationService.addHistoryCase({ patient_id: Number(patientId), complaint: complaint.trim(), relevant_event_ids: relevant });
    setCases((c) => [...c, row]); setComplaint(""); setRelevant([]); setResult(null);
  });
  const remove = (id) => guard("delete", async () => { await evaluationService.deleteHistoryCase(id); setCases((c) => c.filter((x) => x.id !== id)); setResult(null); });
  const run = () => guard("run", async () => setResult(await evaluationService.runHistoryComparison({ provider, model })));
  const patientName = (id) => patients.find((p) => p.id === id)?.name || `#${id}`;

  return (
    <Card className="mb-6 p-6">
      <h2 className="text-xl font-black">{t("admin.evaluation.historyBench.title")}</h2>
      <p className="mb-4 text-ink-muted">{t("admin.evaluation.historyBench.hint")}</p>
      {error && <div className="mb-3"><Alert type="error">{error}</Alert></div>}

      <div className="grid gap-3 md:grid-cols-2">
        <select value={patientId} onChange={(e) => loadTimeline(e.target.value)} className={field} aria-label={t("admin.evaluation.historyBench.patient")}>
          <option value="">{t("admin.evaluation.historyBench.patient")}</option>
          {patients.map((p) => <option key={p.id} value={p.id}>{p.name} (#{p.id})</option>)}
        </select>
        <input value={complaint} onChange={(e) => setComplaint(e.target.value)} maxLength={1000} placeholder={t("admin.evaluation.historyBench.complaint")} aria-label={t("admin.evaluation.historyBench.complaint")} className={field} />
      </div>

      {patientId && (
        <div className="mt-3 max-h-60 overflow-y-auto rounded-xl border border-line">
          {busy === "timeline" ? <p className="p-4 text-ink-muted">{t("common.loading")}</p> : !events.length ? <p className="p-4 text-ink-muted">{t("admin.evaluation.historyBench.noEvents")}</p> : (
            <ul className="divide-y divide-line">
              {events.map((e) => (
                <li key={e.id}>
                  <label className="flex cursor-pointer items-start gap-3 px-4 py-3 hover:bg-surface">
                    <input type="checkbox" className="mt-1 h-4 w-4 accent-brand-700" checked={relevant.includes(e.id)}
                      onChange={() => setRelevant((r) => (r.includes(e.id) ? r.filter((x) => x !== e.id) : [...r, e.id]))} />
                    <span><span className="font-bold">{e.label}</span> <span dir="ltr" className="text-sm text-ink-muted">{e.date || "-"}</span><br /><span className="text-sm text-ink-muted">{e.text}</span></span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <div className="mt-3"><Button fullWidth={false} onClick={save} disabled={!patientId || complaint.trim().length < 2 || !!busy}>{t("admin.evaluation.historyBench.addCase")}</Button></div>

      {cases.length > 0 && (
        <ul className="mt-5 divide-y divide-line rounded-xl border border-line">
          {cases.map((c) => (
            <li key={c.id} className="flex items-center gap-3 px-4 py-3">
              <span className="flex-1"><span className="font-bold">{patientName(c.patientId)}</span> · {c.complaint}
                <span dir="ltr" className="ms-2 text-sm text-ink-muted">{c.relevantEventIds.length} {t("admin.evaluation.historyBench.relevant")}</span></span>
              <Button variant="secondary" size="sm" fullWidth={false} onClick={() => remove(c.id)} disabled={!!busy}>{t("admin.evaluation.historyBench.remove")}</Button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-5 flex flex-wrap items-end gap-3">
        <select value={provider} onChange={(e) => setProvider(e.target.value)} className={field} aria-label="provider">
          {["groq", "ollama"].filter((k) => models[k]?.length).map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <select value={model} onChange={(e) => setModel(e.target.value)} className={field} aria-label="model">
          {(models[provider] || []).map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        <Button fullWidth={false} onClick={run} disabled={!cases.length || !model || !!busy}>{busy === "run" ? t("admin.evaluation.historyBench.running") : t("admin.evaluation.historyBench.run")}</Button>
      </div>

      {result && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-start">
            <thead><tr className="text-ink-muted"><th className="py-2 text-start">{t("admin.evaluation.historyBench.method")}</th><th className="text-start">{t("admin.evaluation.historyBench.precision")}</th><th className="text-start">{t("admin.evaluation.historyBench.recall")}</th><th className="text-start">F1</th></tr></thead>
            <tbody>
              {MODES.map((m) => (
                <tr key={m} className="border-t border-line">
                  <td className="py-2 font-bold">{t(`admin.evaluation.historyBench.mode.${m}`)}</td>
                  <td dir="ltr" className="text-start">{pct(result[m]?.precision)}</td><td dir="ltr" className="text-start">{pct(result[m]?.recall)}</td><td dir="ltr" className="text-start">{pct(result[m]?.f1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
