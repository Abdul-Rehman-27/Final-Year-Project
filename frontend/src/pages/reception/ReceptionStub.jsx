import { Link } from "react-router-dom";
import Card from "../../components/common/Card.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";

/** Placeholder for the reception screens that are built in a later phase (Book appointment, Appointments, Patient queue, Doctor slots). */
export default function ReceptionStub({ titleKey }) {
  const { t } = useLanguage();
  return (
    <div className="pt-2">
      <h1 className="mb-5 text-3xl font-black">{t(titleKey)}</h1>
      <Card className="space-y-3 p-6"><p className="text-ink-muted">{t("reception.comingSoon")}</p><Link to="/receptionist" className="font-bold text-brand-700 hover:underline">{t("reception.backToDashboard")}</Link></Card>
    </div>
  );
}
