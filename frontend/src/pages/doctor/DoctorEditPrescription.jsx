import { useRef, useState } from "react";

import Alert from "../../components/common/Alert.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import InfoGrid from "../../components/common/InfoGrid.jsx";
import MedicineRowsEditor from "../../components/doctor/MedicineRowsEditor.jsx";
import { SectionLabel, errorText } from "../../components/doctor/DoctorCommon.jsx";
import { useDoctorContext } from "../../context/DoctorContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { doctorPortalService } from "../../services/doctorPortalService.js";
import { printPrescription } from "../../components/doctor/print/PrintDocuments.jsx";
import { formatDate } from "../../utils/datetime.js";
import { fill } from "../../utils/format.js";

const FIELD_MAX = { medicine: 100, dosage: 60, timing: 80 };

/** Edit an existing prescription in place (embedded in the Prescriptions screen). Rx number, patient and issue date stay fixed. */
export default function DoctorEditPrescription({ detail, onSaved, onCancel }) {
  const { t, lang } = useLanguage();
  const { hospital } = useDoctorContext();
  const nextRowId = useRef((detail.items || []).length + 2);
  const [rows, setRows] = useState(() => {
    const items = (detail.items || []).map((item, index) => ({ id: index + 1, medicine: item.medicine, dosage: item.dosage, timing: item.timing }));
    return items.length ? items : [{ id: 1, medicine: "", dosage: "", timing: "" }];
  });
  const [duration, setDuration] = useState(String(detail.duration_days ?? 14));
  const [instructions, setInstructions] = useState(detail.instructions || "");
  const [rowErrors, setRowErrors] = useState({});
  const [durationError, setDurationError] = useState(null);
  const [formError, setFormError] = useState(null);
  const [serverError, setServerError] = useState(null);
  const [busy, setBusy] = useState(false);

  const patient = detail.patient || { name: detail.patient_name };

  const changeRow = (index, field, value) => {
    setRows((current) => current.map((row, rowIndex) => rowIndex === index ? { ...row, [field]: value } : row));
    setRowErrors((current) => (current[index]?.[field] ? { ...current, [index]: { ...current[index], [field]: null } } : current));
    setFormError(null);
    setServerError(null);
  };
  const addRow = () => {
    if (rows.length < 10) {
      setRows((current) => [...current, { id: nextRowId.current++, medicine: "", dosage: "", timing: "" }]);
      setFormError(null);
    }
  };
  const removeRow = (index) => {
    setRows((current) => current.filter((_, rowIndex) => rowIndex !== index));
    setRowErrors((current) => {
      const next = {};
      Object.entries(current).forEach(([key, errors]) => {
        const i = Number(key);
        if (i < index) next[i] = errors;
        if (i > index) next[i - 1] = errors;
      });
      return next;
    });
    setFormError(null);
  };

  const validate = () => {
    const errorsByIndex = {};
    const filled = rows.filter((row) => row.medicine.trim() || row.dosage.trim() || row.timing.trim());
    filled.forEach((row) => {
      const index = rows.findIndex((item) => item.id === row.id);
      const errors = {};
      Object.entries(FIELD_MAX).forEach(([field, max]) => {
        if (!row[field].trim() || row[field].length > max) errors[field] = "doctor.rx.required";
      });
      if (Object.keys(errors).length) errorsByIndex[index] = errors;
    });
    const numeric = Number(duration);
    const invalidDuration = !Number.isInteger(numeric) || numeric < 1 || numeric > 365;
    setRowErrors(errorsByIndex);
    setDurationError(invalidDuration ? "doctor.rx.invalidDuration" : null);
    setFormError(filled.length ? null : "doctor.rx.noMedicines");
    setServerError(null);
    return filled.length > 0 && !Object.keys(errorsByIndex).length && !invalidDuration ? filled : null;
  };

  const save = async (event) => {
    event.preventDefault();
    const items = validate();
    if (!items) return;
    setBusy(true);
    try {
      const result = await doctorPortalService.updatePrescription(detail.id, {
        items: items.map(({ medicine, dosage, timing }) => ({ medicine: medicine.trim(), dosage: dosage.trim(), timing: timing.trim() })),
        duration_days: Number(duration),
        instructions: instructions.trim(),
      });
      onSaved?.(result);
    } catch (requestError) {
      setServerError(requestError);
    } finally {
      setBusy(false);
    }
  };

  const preview = () => {
    const items = rows
      .filter((row) => row.medicine.trim() || row.dosage.trim() || row.timing.trim())
      .map(({ medicine, dosage, timing }) => ({ medicine, dosage, timing }));
    printPrescription({ ...detail, duration_days: Number(duration) || detail.duration_days, items, instructions }, hospital, { draft: true });
  };

  return (
    <Card className="min-w-0 space-y-6 p-5">
      <div>
        <h2 className="text-xl font-black">{t("doctor.rx.editTitle")}</h2>
        <p className="text-sm text-ink-muted">{fill(t("doctor.rx.editSubtitle"), { rx: detail.rx_no, patient: patient.name || detail.patient_name || "—" })}</p>
      </div>
      {(serverError || formError) && <Alert>{serverError ? errorText(t, serverError) : t(formError)}</Alert>}

      <InfoGrid items={[
        { label: t("doctor.rx.number"), value: <bdi dir="ltr">{detail.rx_no}</bdi> },
        { label: t("doctor.rx.issued"), value: formatDate(detail.issued_on, lang, hospital?.timezone) },
        { label: t("doctor.rx.patient"), value: patient.name || detail.patient_name || "—" },
      ]} />

      <form onSubmit={save} noValidate>
        <section>
          <SectionLabel>{t("doctor.rx.medicines")}</SectionLabel>
          <MedicineRowsEditor rows={rows} onChange={changeRow} onAdd={addRow} onRemove={removeRow} errors={rowErrors} t={t} />
        </section>

        <div className="mt-6 grid gap-5 sm:grid-cols-2">
          <label className="block">
            <span className="mb-2 block text-xs font-bold uppercase tracking-[.08em] text-ink-muted">{t("doctor.rx.duration")}</span>
            <input
              type="number" min="1" max="365" step="1" value={duration}
              aria-invalid={Boolean(durationError)}
              onChange={(event) => { setDuration(event.target.value); setDurationError(null); setServerError(null); }}
              className={`w-full rounded-xl border bg-white px-4 py-3.5 text-base text-ink outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-100 ${durationError ? "border-red-500" : "border-line"}`}
            />
            {durationError && <span role="alert" className="mt-1 block text-xs font-semibold text-red-700">{t(durationError)}</span>}
          </label>
        </div>

        <label className="mt-6 block">
          <span className="mb-2 block text-xs font-bold uppercase tracking-[.08em] text-ink-muted">{t("doctor.rx.instructions")}</span>
          <textarea
            rows={4} maxLength={1000} value={instructions}
            onChange={(event) => { setInstructions(event.target.value); setServerError(null); }}
            className="block w-full rounded-xl border border-line bg-white px-4 py-3 text-base text-ink outline-none focus:border-brand-600 focus:ring-2 focus:ring-brand-100"
          />
        </label>

        <div className="mt-6 flex flex-wrap justify-end gap-3">
          <Button type="button" variant="secondary" fullWidth={false} onClick={() => onCancel?.()}>{t("doctor.common.cancel")}</Button>
          <Button type="button" variant="secondary" fullWidth={false} onClick={preview}>{t("doctor.rx.preview")}</Button>
          <Button type="submit" fullWidth={false} loading={busy}>{t("doctor.rx.update")}</Button>
        </div>
      </form>
    </Card>
  );
}
