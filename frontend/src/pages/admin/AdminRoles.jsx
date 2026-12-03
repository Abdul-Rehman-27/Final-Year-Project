import { useEffect, useState } from "react";

import RoleFormModal from "../../components/admin/RoleFormModal.jsx";
import RolePermissionEditor from "../../components/admin/RolePermissionEditor.jsx";
import Alert from "../../components/common/Alert.jsx";
import Badge from "../../components/common/Badge.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import ConfirmDialog from "../../components/common/ConfirmDialog.jsx";
import PageHeader from "../../components/common/PageHeader.jsx";
import { NAV_ICONS } from "../../components/layout/navIcons.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import useRoles from "../../hooks/useRoles.js";
import { roleName } from "../../utils/roles.js";

/**
 * Admin > Roles. Left: list of roles (add / pick one). Right: the picked role's details and a switch
 * for every permission - only the switched-on permissions are active for that role.
 */
export default function AdminRoles() {
  const { t } = useLanguage();
  const { roles, loading, error: rolesError, addRole, updateRole, savePermissions, removeRole } = useRoles();
  const { permissions, error: permissionsError } = usePermissions();

  const [selectedId, setSelectedId] = useState(null);
  const [form, setForm] = useState({ open: false, role: null });
  const [toDelete, setToDelete] = useState(null);
  const [notice, setNotice] = useState("");

  // Select the first role once the list has loaded (and again if the selected one disappears)
  useEffect(() => {
    if (roles.length && !roles.some((r) => r.id === selectedId)) setSelectedId(roles[0].id);
  }, [roles, selectedId]);

  const selected = roles.find((r) => r.id === selectedId);
  const closeForm = () => setForm({ open: false, role: null });

  const handleSubmit = async (values) => {
    if (form.role) {
      await updateRole(form.role.id, values);
      setNotice(t("admin.rolesPage.updated"));
    } else {
      const role = await addRole(values);
      setSelectedId(role.id);
      setNotice(t("admin.rolesPage.created"));
    }
    closeForm();
  };

  const handleSavePermissions = async (ids) => {
    await savePermissions(selected.id, ids);
    setNotice(t("admin.rolesPage.saved"));
  };

  const handleDelete = async () => {
    try {
      await removeRole(toDelete.id);
    } catch (err) {
      const key = err?.code === "IN_USE" ? "inUse" : err?.code === "SYSTEM" ? "systemLocked" : null;
      throw new Error(key ? t(`admin.rolesPage.${key}`) : t("auth.errors.generic"));
    }
    setToDelete(null);
    setNotice(t("admin.rolesPage.deleted"));
  };

  return (
    <>
      <PageHeader title={t("admin.nav.roles")} icon={NAV_ICONS.roles} />

      {notice && (
        <div className="mb-4">
          <Alert type="info">{notice}</Alert>
        </div>
      )}

      {(rolesError || permissionsError) && <div className="mb-4"><Alert>{t("admin.loadError")}</Alert></div>}

      <div className="grid gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
        {/* Roles list */}
        <Card className="h-fit p-4">
          <div className="mb-3 flex items-center justify-between gap-2 px-2">
            <h2 className="text-xl font-black">{t("admin.rolesPage.listTitle")}</h2>
            <Button size="sm" fullWidth={false} onClick={() => setForm({ open: true, role: null })}>
              + {t("admin.rolesPage.add")}
            </Button>
          </div>

          {loading ? (
            <div className="space-y-2" role="status"><span className="sr-only">{t("common.loading")}</span>{[0, 1, 2].map((i) => <div key={i} className="skeleton h-[72px] rounded-xl" />)}</div>
          ) : (
            <ul className="stagger space-y-2">
              {roles.map((r) => {
                const active = r.id === selectedId;
                const share = permissions.length ? Math.round((r.permissionIds.length / permissions.length) * 100) : 0;
                return (
                  <li key={r.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(r.id)}
                      aria-pressed={active}
                      className={`group w-full rounded-xl border px-4 py-3 text-start transition-all duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 ${
                        active
                          ? "border-transparent bg-brand-gradient text-white shadow-glow"
                          : "border-line bg-white hover:-translate-y-0.5 hover:border-brand-600/30 hover:shadow-soft"
                      }`}
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span className="font-bold">{roleName(t, r)}</span>
                        {r.system && <svg viewBox="0 0 24 24" className={`h-4 w-4 shrink-0 ${active ? "text-white/80" : "text-ink-muted"}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>}
                      </span>
                      <span className={`mt-0.5 block text-sm ${active ? "text-white/80" : "text-ink-muted"}`}>
                        <span className="tabular-nums">{r.permissionIds.length} / {permissions.length}</span>{" "}
                        {t("admin.nav.permissions")} · {r.memberCount} {t("admin.rolesPage.staff")}
                      </span>
                      <span className={`mt-2 block h-1.5 overflow-hidden rounded-full ${active ? "bg-white/25" : "bg-divider"}`}>
                        <span className={`block h-full rounded-full transition-all duration-500 ${active ? "bg-white" : "bg-brand-gradient"}`} style={{ width: `${share}%` }} />
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        {/* Permission editor of the selected role */}
        <Card className="p-6">
          {!selected ? (
            <p className="text-ink-muted">{t("admin.rolesPage.selectRole")}</p>
          ) : (
            <>
              <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-2xl font-black">
                    {t("admin.rolesPage.permissionsFor")} {roleName(t, selected)}
                  </h2>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-ink-muted">
                    {selected.system && <Badge>{t("admin.rolesPage.system")}</Badge>}
                    {selected.description && <span>{selected.description}</span>}
                  </div>
                </div>
                <div className="flex gap-2">
                  <Button variant="secondary" size="sm" fullWidth={false} onClick={() => setForm({ open: true, role: selected })}>
                    {t("admin.edit")}
                  </Button>
                  {!selected.system && (
                    <Button variant="dangerOutline" size="sm" fullWidth={false} onClick={() => setToDelete(selected)}>
                      {t("admin.delete")}
                    </Button>
                  )}
                </div>
              </div>

              <RolePermissionEditor role={selected} permissions={permissions} onSave={handleSavePermissions} />
            </>
          )}
        </Card>
      </div>

      <RoleFormModal open={form.open} role={form.role} onClose={closeForm} onSubmit={handleSubmit} />
      <ConfirmDialog
        open={!!toDelete}
        title={t("admin.rolesPage.deleteTitle")}
        itemName={toDelete ? roleName(t, toDelete) : ""}
        onConfirm={handleDelete}
        onClose={() => setToDelete(null)}
      />
    </>
  );
}
