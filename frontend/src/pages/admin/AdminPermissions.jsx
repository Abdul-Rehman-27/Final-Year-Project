import { useMemo, useState } from "react";

import PermissionFormModal from "../../components/admin/PermissionFormModal.jsx";
import Alert from "../../components/common/Alert.jsx";
import Button from "../../components/common/Button.jsx";
import Card from "../../components/common/Card.jsx";
import ConfirmDialog from "../../components/common/ConfirmDialog.jsx";
import DataTable from "../../components/common/DataTable.jsx";
import PageHeader from "../../components/common/PageHeader.jsx";
import SearchInput from "../../components/common/SearchInput.jsx";
import SectionHeader from "../../components/common/SectionHeader.jsx";
import { NAV_ICONS } from "../../components/layout/navIcons.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import usePermissions from "../../hooks/usePermissions.js";

/** Admin > Permissions: define, edit and delete the permissions that can be given to roles. */
export default function AdminPermissions() {
  const { t } = useLanguage();
  const { permissions, loading, error, addPermission, updatePermission, removePermission } = usePermissions();
  const [form, setForm] = useState({ open: false, permission: null });
  const [toDelete, setToDelete] = useState(null);
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return permissions;
    return permissions.filter((p) => `${p.name} ${p.code} ${p.description || ""}`.toLowerCase().includes(q));
  }, [permissions, query]);

  const closeForm = () => setForm({ open: false, permission: null });

  const handleSubmit = async (values) => {
    if (form.permission) {
      await updatePermission(form.permission.id, values);
      setNotice(t("admin.permissions.updated"));
    } else {
      await addPermission(values);
      setNotice(t("admin.permissions.created"));
    }
    closeForm();
  };

  const handleDelete = async () => {
    try {
      await removePermission(toDelete.id);
    } catch {
      throw new Error(t("auth.errors.generic"));
    }
    setToDelete(null);
    setNotice(t("admin.permissions.deleted"));
  };

  const columns = [
    { header: t("admin.permissions.name"), render: (p) => <span className="font-bold">{p.name}</span> },
    {
      header: t("admin.permissions.code"),
      render: (p) => (
        <code className="inline-block rounded-md border border-brand-200/60 bg-brand-50 px-2 py-1 font-mono text-sm text-brand-800">
          {p.code}
        </code>
      ),
    },
    { header: t("admin.permissions.description"), render: (p) => <span className="text-ink-muted">{p.description || "-"}</span> },
    {
      header: t("admin.permissions.usedBy"),
      render: (p) => <span className="inline-flex min-w-[2rem] justify-center rounded-full bg-surface px-2.5 py-0.5 font-bold tabular-nums">{p.roleCount}</span>,
    },
    {
      header: "",
      className: "text-end",
      render: (p) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" fullWidth={false} onClick={() => setForm({ open: true, permission: p })}>
            {t("admin.edit")}
          </Button>
          <Button variant="dangerOutline" size="sm" fullWidth={false} onClick={() => setToDelete(p)}>
            {t("admin.delete")}
          </Button>
        </div>
      ),
    },
  ];

  return (
    <>
      <PageHeader title={t("admin.nav.permissions")} icon={NAV_ICONS.permissions} />
      <Card className="overflow-hidden">
        <SectionHeader icon={NAV_ICONS.permissions} title={t("admin.nav.permissions")} count={loading ? null : permissions.length}>
          <SearchInput value={query} onChange={setQuery} placeholder={t("common.search")} className="w-full sm:w-64" />
          <Button fullWidth={false} size="sm" onClick={() => setForm({ open: true, permission: null })}>
            + {t("admin.permissions.add")}
          </Button>
        </SectionHeader>

        {notice && (
          <div className="px-6 pb-4">
            <Alert type="info">{notice}</Alert>
          </div>
        )}

        {error && <div className="px-6 pb-4"><Alert>{t("admin.loadError")}</Alert></div>}

        <DataTable
          columns={columns}
          rows={visible}
          loading={loading}
          loadingText={t("common.loading")}
          emptyText={query ? t("common.noMatches") : t("admin.permissions.empty")}
        />
      </Card>

      <PermissionFormModal open={form.open} permission={form.permission} onClose={closeForm} onSubmit={handleSubmit} />
      <ConfirmDialog
        open={!!toDelete}
        title={t("admin.permissions.deleteTitle")}
        itemName={toDelete?.name}
        message={
          toDelete?.roleCount > 0
            ? `${t("admin.permissions.deleteWarning")} ${t("admin.confirm.irreversible")}`
            : t("admin.confirm.irreversible")
        }
        onConfirm={handleDelete}
        onClose={() => setToDelete(null)}
      />
    </>
  );
}
