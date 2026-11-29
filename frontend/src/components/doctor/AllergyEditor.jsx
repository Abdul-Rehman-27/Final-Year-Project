import { useCallback, useEffect, useState } from "react";
import Alert from "../common/Alert.jsx";
import Button from "../common/Button.jsx";
import Modal from "../common/Modal.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { doctorPortalService, errorText } from "../../services/doctorPortalService.js";
import { formatShort } from "../../utils/datetime.js";
import { fill } from "../../utils/format.js";
import { historyLine, reasonValid } from "../../utils/allergyRules.js";

const field = "w-full rounded-xl border border-line bg-white px-3 py-2";
const EMPTY = { substance: "", reaction: "", severity: "", note: "" };

/** Add, edit and soft-delete allergies (delete needs a reason of 5+ characters), "no known allergies", and the history.
 *  `data` is the GET /allergies result; `onChanged(newData)` lets the page refresh its card without reloading the summary. */
export default function AllergyEditor({ open, patientId, data, timeZone, onChanged, onClose }) {
  const { t, lang } = useLanguage();
  const [form, setForm] = useState(null);          // null = closed, {id?, ...fields}
  const [deleting, setDeleting] = useState(null);  // {id, reason}
  const [history, setHistory] = useState(null);    // null = hidden
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const when = (iso) => formatShort(iso, lang, timeZone);

  const refresh = useCallback(async () => {
    const next = await doctorPortalService.getAllergies(patientId);
    onChanged(next);
    return next;
  }, [patientId, onChanged]);
  const loadHistory = useCallback(async () => setHistory((await doctorPortalService.getAllergyHistory(patientId)).items), [patientId]);
  useEffect(() => { if (!open) { setForm(null); setDeleting(null); setHistory(null); setError(null); } }, [open]);

  const run = async (action) => {
    setBusy(true); setError(null);
    try { await action(); await refresh(); if (history) await loadHistory(); }
    catch (err) { setError(err); }
    finally { setBusy(false); }
  };
  const save = () => run(async () => {
    const body = { substance: form.substance, reaction: form.reaction, severity: form.severity, note: form.note };
    if (form.id) await doctorPortalService.updateAllergy(patientId, form.id, body); else await doctorPortalService.addAllergy(patientId, body);
    setForm(null);
  });
  const confirmDelete = () => run(async () => { await doctorPortalService.deleteAllergy(patientId, deleting.id, deleting.reason); setDeleting(null); });
  const toggleHistory = () => (history ? setHistory(null) : run(loadHistory));
  const items = data?.items || [];
  const reasonOk = deleting ? reasonValid(deleting.reason) : false;

  return (
    <Modal open={open} title={t("doctor.allergy.edit")} onClose={onClose}>
      <div className="space-y-4">
        {error && <Alert>{errorText(t, error)}</Alert>}
        {items.length === 0 && data?.no_known_allergies && (
          <p className="font-bold">{t("doctor.allergy.noKnown")} · {fill(t("doctor.allergy.noKnownConfirmed"), { who: data.status?.confirmed_by_name || "—", date: when(data.status?.confirmed_at) })}</p>
        )}
        <ul className="divide-y divide-line">
          {items.map((row) => (
            <li key={row.id} className="space-y-1 py-3 first:pt-0">
              <p className="font-bold">{row.substance} {row.severity && <span className="font-normal text-ink-muted">· {t(`doctor.allergy.severities.${row.severity}`)}</span>}</p>
              {(row.reaction || row.note) && <p className="text-ink-muted">{[row.reaction, row.note].filter(Boolean).join(" · ")}</p>}
              <p className="text-xs text-ink-muted">{fill(t("doctor.allergy.lastChanged"), { who: row.last_changed_by_name || "—", date: when(row.last_changed_at) })}</p>
              {deleting?.id === row.id ? (
                <div className="space-y-2 rounded-xl border border-amber-400 bg-amber-50 p-3">
                  <label className="block text-sm font-bold" htmlFor={`reason-${row.id}`}>{t("doctor.allergy.deleteReason")}</label>
                  <textarea id={`reason-${row.id}`} className={field} rows={2} value={deleting.reason} onChange={(e) => setDeleting({ ...deleting, reason: e.target.value })} />
                  <p className={`text-xs ${deleting.reason && !reasonOk ? "font-bold text-red-700" : "text-ink-muted"}`}>
                    {deleting.reason && !reasonOk ? t("doctor.allergy.reasonShort") : t("doctor.allergy.reasonHelp")}
                  </p>
                  <div className="flex gap-2">
                    <Button fullWidth={false} disabled={!reasonOk || busy} onClick={confirmDelete}>{t("doctor.allergy.confirmDelete")}</Button>
                    <Button variant="secondary" fullWidth={false} onClick={() => setDeleting(null)}>{t("doctor.allergy.cancel")}</Button>
                  </div>
                </div>
              ) : (
                <div className="flex gap-2">
                  <Button variant="secondary" fullWidth={false} onClick={() => setForm({ id: row.id, substance: row.substance, reaction: row.reaction, severity: row.severity, note: row.note })}>{t("doctor.allergy.editRow")}</Button>
                  <Button variant="secondary" fullWidth={false} onClick={() => setDeleting({ id: row.id, reason: "" })}>{t("doctor.allergy.deleteRow")}</Button>
                </div>
              )}
            </li>
          ))}
        </ul>

        {form ? (
          <div className="space-y-2 rounded-xl border border-line p-3">
            <input className={field} aria-label={t("doctor.allergy.substance")} placeholder={t("doctor.allergy.substance")} maxLength={120} value={form.substance} onChange={(e) => setForm({ ...form, substance: e.target.value })} />
            <input className={field} aria-label={t("doctor.allergy.reaction")} placeholder={t("doctor.allergy.reaction")} maxLength={200} value={form.reaction} onChange={(e) => setForm({ ...form, reaction: e.target.value })} />
            <select className={field} aria-label={t("doctor.allergy.severity")} value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
              {["", "mild", "moderate", "severe"].map((v) => <option key={v} value={v}>{t(`doctor.allergy.severities.${v}`)}</option>)}
            </select>
            <input className={field} aria-label={t("doctor.allergy.note")} placeholder={t("doctor.allergy.note")} maxLength={500} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
            <div className="flex gap-2">
              <Button fullWidth={false} disabled={!form.substance.trim() || busy} onClick={save}>{t("doctor.allergy.save")}</Button>
              <Button variant="secondary" fullWidth={false} onClick={() => setForm(null)}>{t("doctor.allergy.cancel")}</Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button fullWidth={false} onClick={() => setForm({ ...EMPTY })}>{t("doctor.allergy.add")}</Button>
            {items.length === 0 && (
              <Button variant="secondary" fullWidth={false} disabled={busy} onClick={() => run(() => doctorPortalService.setAllergyStatus(patientId, !data?.no_known_allergies))}>
                {t(data?.no_known_allergies ? "doctor.allergy.clearNoKnown" : "doctor.allergy.setNoKnown")}
              </Button>
            )}
          </div>
        )}

        <div>
          <Button variant="secondary" fullWidth={false} onClick={toggleHistory}>{t(history ? "doctor.allergy.hideHistory" : "doctor.allergy.history")}</Button>
          {history && (history.length === 0 ? <p className="mt-2 text-ink-muted">{t("doctor.allergy.historyEmpty")}</p> : (
            <ol className="mt-3 space-y-2">
              {history.map((entry) => {
                const line = historyLine(entry);
                return <li key={entry.id} className={`text-sm ${entry.deleted ? "text-red-800" : ""}`}>{fill(t(`doctor.allergy.hist.${line.key}`), { ...line.values, date: when(entry.changed_at) })}</li>;
              })}
            </ol>
          ))}
        </div>
      </div>
    </Modal>
  );
}
