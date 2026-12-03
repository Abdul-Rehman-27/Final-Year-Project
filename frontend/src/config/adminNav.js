// Sidebar links of the admin portal. `labelKey` is an i18n key, `icon` a key of NAV_ICONS.
export const ADMIN_NAV = [
  { to: "/admin", labelKey: "admin.nav.overview", end: true, icon: "dashboard" },
  { to: "/admin/staff", labelKey: "admin.nav.staff", icon: "staff" },
  { to: "/admin/departments", labelKey: "admin.nav.departments", icon: "departments" },
  { to: "/admin/hospital-profile", labelKey: "admin.nav.hospitalProfile", icon: "hospital" },
  { to: "/admin/roles", labelKey: "admin.nav.roles", icon: "roles" },
  { to: "/admin/permissions", labelKey: "admin.nav.permissions", icon: "permissions" },
  { to: "/admin/knowledge-base", labelKey: "admin.nav.knowledgeBase", icon: "knowledge" },
  { to: "/admin/evaluation", labelKey: "admin.nav.evaluation", icon: "evaluation" },
  { to: "/admin/audit-logs", labelKey: "admin.nav.auditLogs", icon: "audit" },
];
