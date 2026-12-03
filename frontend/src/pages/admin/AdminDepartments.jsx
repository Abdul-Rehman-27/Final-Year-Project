import { useMemo, useState } from "react";

import DepartmentFormModal from "../../components/admin/DepartmentFormModal.jsx";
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
import useDepartments from "../../hooks/useDepartments.js";

/** Admin > Departments: define, edit and delete hospital departments. */
export default function AdminDepartments() {
  const { t } = useLanguage();
  const { departments, loading, error, addDepartment, updateDepartment, removeDepartment } = useDepartments();
  const [form, setForm] = useState({ open: false, department: null });
  const [toDelete, setToDelete] = useState(null);
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return departments;
    return departments.filter((d) => `${d.name} ${d.description || ""}`.toLowerCase().includes(q));
  }, [departments, query]);

  const closeForm = () => setForm({ open: false, department: null });

  const handleSubmit = async (values) => {
    if (form.department) {
      await updateDepartment(form.department.id, values);
      setNotice(t("admin.departments.updated"));
    } else {
      await addDepartment(values);
      setNotice(t("admin.departments.created"));
    }
    closeForm();
  };

  const handleDelete = async () => {
    try {
      await removeDepartment(toDelete.id);
    } catch (err) {
      throw new Error(err?.code === "IN_USE" ? t("admin.departments.inUse") : t("auth.errors.generic"));
    }
    setToDelete(null);
    setNotice(t("admin.departments.deleted"));
  };

  const columns = [
    {
      header: t("admin.departments.name"),
      render: (d) => (
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-sm font-black text-brand-700">{d.name.slice(0, 2).toUpperCase()}</span>
          <span className="font-bold">{d.name}</span>
        </div>
      ),
    },
    { header: t("admin.departments.description"), render: (d) => <span className="text-ink-muted">{d.description || "-"}</span> },
    {
      header: t("admin.departments.staff"),
      render: (d) => <span className="inline-flex min-w-[2rem] justify-center rounded-full bg-surface px-2.5 py-0.5 font-bold tabular-nums">{d.staffCount}</span>,
    },
    {
      header: "",
      className: "text-end",
      render: (d) => (
        <div className="flex justify-end gap-2">
          <Button variant="secondary" size="sm" fullWidth={false} onClick={() => setForm({ open: true, department: d })}>
            {t("admin.edit")}
          </Button>
          <Button variant="dangerOutline" size="sm" fullWidth={false} onClick={() => setToDelete(d)}>
            {t("admin.delete")}
          </Button>
        </div>
      ),
    },
  ];

  return (
    <>
      <PageHeader title={t("admin.nav.departments")} icon={NAV_ICONS.departments} />
      <Card className="overflow-hidden">
        <SectionHeader icon={NAV_ICONS.departments} title={t("admin.nav.departments")} count={loading ? null : departments.length}>
          <SearchInput value={query} onChange={setQuery} placeholder={t("common.search")} className="w-full sm:w-64" />
          <Button fullWidth={false} size="sm" onClick={() => setForm({ open: true, department: null })}>
            + {t("admin.departments.add")}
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
          emptyText={query ? t("common.noMatches") : t("admin.departments.empty")}
        />
      </Card>

      <DepartmentFormModal open={form.open} department={form.department} onClose={closeForm} onSubmit={handleSubmit} />
      <ConfirmDialog
        open={!!toDelete}
        title={t("admin.departments.deleteTitle")}
        itemName={toDelete?.name}
        onConfirm={handleDelete}
        onClose={() => setToDelete(null)}
      />
    </>
  );
}
