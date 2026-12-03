import { useEffect, useState } from "react";
import Alert from "../../components/common/Alert.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import Input from "../../components/common/Input.jsx";
import PageHeader from "../../components/common/PageHeader.jsx";
import Toggle from "../../components/common/Toggle.jsx";
import { NAV_ICONS } from "../../components/layout/navIcons.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { hospitalProfileService } from "../../services/hospitalProfileService.js";
import { toRequest, validateHospitalProfile } from "../../utils/hospitalProfile.js";

const blank = { name: "", address: "", phone: "", email: "", emergencyNumber: "", open24Hours: true, opensAt: "", closesAt: "", labOpensAt: "", labClosesAt: "" };
const ICON = {
  general: <path d="M3 21h18M5 21V7l7-4 7 4v14M9 21v-5h6v5" />,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  lab: <path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3" />,
  pin: <><path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z" /><circle cx="12" cy="9" r="2.5" /></>,
  phone: <path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2" />,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 7 9 6 9-6" /></>,
  alert: <path d="M12 8v5m0 3.5h.01M10.3 3.9 2.4 17.6A2 2 0 0 0 4.1 20.6h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />,
};
const Svg = ({ name, className = "h-5 w-5" }) => <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICON[name]}</svg>;

function FormSection({ icon, title, hint, children }) {
  return (
    <Card className="space-y-5 p-6">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-tint text-brand-700"><Svg name={icon} /></span>
        <div><h2 className="text-xl font-black">{title}</h2>{hint && <p className="text-sm text-ink-muted">{hint}</p>}</div>
      </div>
      {children}
    </Card>
  );
}

/** Card that shows the profile the way patients will see it, updated while typing. */
function HospitalPreview({ values, t }) {
  const hours = values.open24Hours ? t("admin.hospital.open24") : values.opensAt && values.closesAt ? `${values.opensAt} – ${values.closesAt}` : "—";
  const lab = values.labOpensAt && values.labClosesAt ? `${values.labOpensAt} – ${values.labClosesAt}` : hours;
  const rows = [
    ["pin", values.address],
    ["phone", values.phone],
    ["mail", values.email],
  ];
  return (
    <div className="lg:sticky lg:top-6">
      <p className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-[.1em] text-ink-muted">
        <span aria-hidden="true" className="h-2 w-2 animate-pulse-ring rounded-full bg-brand-600" />
        {t("admin.hospitalPreview")}
      </p>
      <div className="overflow-hidden rounded-3xl border border-line/70 bg-white shadow-lift">
        <div className="relative bg-brand-gradient p-6 text-white">
          <div aria-hidden="true" className="dot-grid absolute inset-0 opacity-50" />
          <span className="relative flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-brand-700 shadow-lg">
            <svg viewBox="0 0 24 24" className="h-7 w-7" fill="currentColor" aria-hidden="true"><path d="M10 4h4v6h6v4h-6v6h-4v-6H4v-4h6z" /></svg>
          </span>
          <p className="relative mt-4 break-words text-2xl font-black">{values.name || "—"}</p>
          <span className="relative mt-2 inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-sm font-bold backdrop-blur">
            <Svg name="clock" className="h-4 w-4" /> {hours}
          </span>
        </div>
        <ul className="divide-y divide-divider px-6">
          {rows.map(([icon, value]) => (
            <li key={icon} className="flex items-center gap-3 py-3 text-sm">
              <span className="text-brand-700"><Svg name={icon} className="h-4 w-4" /></span>
              <span className={`min-w-0 break-words ${value ? "font-bold" : "text-ink-muted"}`}>{value || "—"}</span>
            </li>
          ))}
          <li className="flex items-center gap-3 py-3 text-sm">
            <span className="text-brand-700"><Svg name="lab" className="h-4 w-4" /></span>
            <span className="text-ink-muted">{t("admin.hospital.labHours")}:</span>
            <span className="font-bold">{lab}</span>
          </li>
        </ul>
        <div className="m-4 flex items-center gap-3 rounded-2xl bg-red-50 px-4 py-3 text-red-700">
          <Svg name="alert" />
          <div className="min-w-0">
            <p className="text-xs font-bold uppercase tracking-[.08em]">{t("admin.hospital.emergency")}</p>
            <p className="break-words text-lg font-black tabular-nums">{values.emergencyNumber || "—"}</p>
          </div>
        </div>
      </div>
    </div>
  );
}

const fromApi = (d) => ({ ...blank, ...Object.fromEntries(Object.entries(d).map(([k, v]) => [k, v ?? ""])), open24Hours: d.open24Hours !== false });

/** Admin > Hospital Profile: the details patients and doctors see (name, contact, emergency number, opening hours). */
export default function AdminHospitalProfile() {
  const { t } = useLanguage();
  const [values, setValues] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [errors, setErrors] = useState({});
  const [notice, setNotice] = useState(null);
  const [saving, setSaving] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let live = true; setLoadError(false);
    hospitalProfileService.get().then((d) => live && setValues(fromApi(d))).catch(() => live && setLoadError(true));
    return () => { live = false; };
  }, [retry]);

  const set = (k) => (e) => { setValues((v) => ({ ...v, [k]: e.target.value })); setNotice(null); };
  const err = (k) => (errors[k] ? t(`admin.hospital.errors.${errors[k]}`) : undefined);

  const save = async () => {
    const found = validateHospitalProfile(values);
    setErrors(found); setNotice(null);
    if (Object.keys(found).length) return;
    setSaving(true);
    try { setValues(fromApi(await hospitalProfileService.save(toRequest(values)))); setNotice({ type: "success", text: t("admin.hospital.saved") }); }
    catch (e) { setNotice({ type: "error", text: t(e.code === "VALIDATION_ERROR" ? "admin.hospital.errors.invalid" : "auth.errors.generic") }); }
    finally { setSaving(false); }
  };

  if (!values) {
    return <><PageHeader title={t("admin.nav.hospitalProfile")} icon={NAV_ICONS.hospital} />{loadError
      ? <div className="max-w-xl space-y-3"><Alert>{t("auth.errors.generic")}</Alert><Button fullWidth={false} onClick={() => setRetry((x) => x + 1)}>{t("doctor.tryAgain")}</Button></div>
      : <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]" role="status"><span className="sr-only">{t("common.loading")}</span><div className="space-y-4"><div className="skeleton h-72 rounded-2xl" /><div className="skeleton h-40 rounded-2xl" /></div><div className="skeleton h-96 rounded-3xl" /></div>}</>;
  }

  return (
    <>
      <PageHeader title={t("admin.nav.hospitalProfile")} subtitle={t("admin.hospital.subtitle")} icon={NAV_ICONS.hospital} />
      {notice && <div className="mb-4 max-w-3xl"><Alert type={notice.type === "success" ? "success" : undefined}>{notice.text}</Alert></div>}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="stagger space-y-5">
          <FormSection icon="general" title={t("admin.hospital.general")}>
            <Input id="hp-name" label={t("admin.hospital.name")} required value={values.name} onChange={set("name")} error={err("name")} maxLength={100} />
            <Input id="hp-address" label={t("admin.hospital.address")} value={values.address} onChange={set("address")} maxLength={255} />
            <div className="grid gap-4 sm:grid-cols-2">
              <Input id="hp-phone" label={t("admin.hospital.phone")} value={values.phone} onChange={set("phone")} error={err("phone")} />
              <Input id="hp-email" label={t("admin.hospital.email")} value={values.email} onChange={set("email")} error={err("email")} />
            </div>
            <Input id="hp-emergency" label={t("admin.hospital.emergency")} value={values.emergencyNumber} onChange={set("emergencyNumber")} error={err("emergencyNumber")} />
          </FormSection>

          <FormSection icon="clock" title={t("admin.hospital.hours")}>
            <label className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl border px-4 py-3 transition-colors ${values.open24Hours ? "border-brand-600/30 bg-brand-50" : "border-line bg-white"}`}>
              <span className="font-semibold">{t("admin.hospital.open24")}</span>
              <Toggle checked={values.open24Hours} onChange={(v) => { setValues((x) => ({ ...x, open24Hours: v })); setNotice(null); }} label={t("admin.hospital.open24")} />
            </label>
            {!values.open24Hours && (
              <div className="animate-fade-up">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Input id="hp-opens" type="time" label={t("admin.hospital.opensAt")} value={values.opensAt} onChange={set("opensAt")} />
                  <Input id="hp-closes" type="time" label={t("admin.hospital.closesAt")} value={values.closesAt} onChange={set("closesAt")} />
                </div>
                {err("hours") && <p role="alert" className="mt-1.5 text-sm text-red-600">{err("hours")}</p>}
              </div>
            )}
          </FormSection>

          <FormSection icon="lab" title={t("admin.hospital.labHours")} hint={t("admin.hospital.labHint")}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Input id="hp-lab-opens" type="time" label={t("admin.hospital.opensAt")} value={values.labOpensAt} onChange={set("labOpensAt")} />
              <Input id="hp-lab-closes" type="time" label={t("admin.hospital.closesAt")} value={values.labClosesAt} onChange={set("labClosesAt")} />
            </div>
            {err("labHours") && <p role="alert" className="-mt-3 text-sm text-red-600">{err("labHours")}</p>}
            {(values.labOpensAt || values.labClosesAt) && <Button variant="secondary" size="sm" fullWidth={false} onClick={() => setValues((x) => ({ ...x, labOpensAt: "", labClosesAt: "" }))}>{t("admin.hospital.clearLab")}</Button>}
          </FormSection>

          <div className="sticky bottom-4 z-10 flex justify-end rounded-2xl border border-line/70 bg-white/90 p-3 shadow-lift backdrop-blur">
            <Button fullWidth={false} loading={saving} onClick={save}>{t("admin.hospital.save")}</Button>
          </div>
        </div>

        <HospitalPreview values={values} t={t} />
      </div>
    </>
  );
}
