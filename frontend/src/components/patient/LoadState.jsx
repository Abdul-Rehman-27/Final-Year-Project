import { useLanguage } from "../../context/LanguageContext.jsx";
import { patientErrorKey } from "../../services/patientPortalService.js";
import PortalButton from "./PortalButton.jsx";

/** Shows a skeleton while loading or an error with retry; renders children once data is ready. */
export default function LoadState({ loading, error, onRetry, hasData, children }) {
  const { t } = useLanguage();
  if (error) {
    const key = patientErrorKey(error); const msg = t(key);
    return (
      <div role="alert" className="flex animate-fade-up flex-col items-start gap-3 rounded-[14px] border border-red-200 border-s-4 border-s-red-500 bg-red-50 p-4 text-[15px] text-red-800">
        <p>{msg === key ? t("patient.errors.GENERIC") : msg}</p>
        {onRetry && <PortalButton variant="secondary" onClick={onRetry}>{t("patient.retry")}</PortalButton>}
      </div>
    );
  }
  if (loading && !hasData) {
    return (
      <div role="status" className="space-y-3">
        <span className="sr-only">{t("patient.loading")}</span>
        <div className="skeleton h-8 w-1/3" aria-hidden="true" />
        <div className="grid gap-3 sm:grid-cols-3" aria-hidden="true"><div className="skeleton h-24 rounded-2xl" /><div className="skeleton h-24 rounded-2xl" /><div className="skeleton h-24 rounded-2xl" /></div>
        <div className="skeleton h-40 rounded-2xl" aria-hidden="true" />
      </div>
    );
  }
  return children;
}
