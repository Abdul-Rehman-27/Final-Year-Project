import { useEffect, useState } from "react";
import DashboardLayout from "../layout/DashboardLayout.jsx";
import Alert from "../common/Alert.jsx";
import Button from "../common/Button.jsx";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { RECEPTION_NAV } from "../../config/receptionNav.js";
import { receptionService } from "../../services/receptionService.js";

/** Sidebar shell of the receptionist portal. Loads the profile once; child routes render in <Outlet />. */
export default function ReceptionShell() {
  const { user } = useAuth();
  const { t } = useLanguage();
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    setError(false);
    receptionService.getProfile().then((p) => active && setProfile(p)).catch(() => active && setError(true));
    return () => { active = false; };
  }, [retry]);

  if (!profile) {
    return (
      <div className="min-h-screen bg-surface p-8">
        {error ? <div className="max-w-xl space-y-3"><Alert>{t("reception.loadError")}</Alert><Button fullWidth={false} onClick={() => setRetry((x) => x + 1)}>{t("reception.tryAgain")}</Button></div> : t("common.loading")}
      </div>
    );
  }
  return <DashboardLayout variant="portal" navItems={RECEPTION_NAV} portalLabel={t("reception.portalLabel")} userCard={{ name: profile.full_name || user?.full_name, subtitle: t("reception.roleName") }} />;
}
