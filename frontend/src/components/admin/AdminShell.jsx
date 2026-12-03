import DashboardLayout from "../layout/DashboardLayout.jsx";
import { ADMIN_NAV } from "../../config/adminNav.js";
import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";

/** Sidebar shell of the admin portal (portal label + signed-in admin card). Child routes render in <Outlet />. */
export default function AdminShell() {
  const { user } = useAuth();
  const { t } = useLanguage();
  return (
    <DashboardLayout
      navItems={ADMIN_NAV}
      portalLabel={t("admin.portalLabel")}
      userCard={{ name: user?.full_name || t("admin.administrator"), subtitle: t("admin.administrator") }}
    />
  );
}
