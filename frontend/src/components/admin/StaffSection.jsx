import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { useLanguage } from "../../context/LanguageContext.jsx";
import useDepartments from "../../hooks/useDepartments.js";
import useRoles from "../../hooks/useRoles.js";
import { makeRoleLabel } from "../../utils/roles.js";
import Alert from "../common/Alert.jsx";
import Avatar from "../common/Avatar.jsx";
import Badge from "../common/Badge.jsx";
import Button from "../common/Button.jsx";
import Card from "../common/Card.jsx";
import DataTable from "../common/DataTable.jsx";
import SearchInput from "../common/SearchInput.jsx";
import SectionHeader from "../common/SectionHeader.jsx";
import { NAV_ICONS } from "../layout/navIcons.jsx";
import StaffFormModal from "./StaffFormModal.jsx";

/**
 * "Staff accounts" card: title, search, Add staff button, table with Edit buttons and the add/edit dialog.
 * Props come from the useStaff() hook. `limit` shows only the first N rows (used on Overview) with a "View all" link.
 */
export default function StaffSection({ staff, loading, error, addStaff, updateStaff, limit }) {
  const { t } = useLanguage();
  const [modal, setModal] = useState({ open: false, member: null });
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const { roles } = useRoles();
  const { departments } = useDepartments();
  const roleLabel = makeRoleLabel(t, roles);
  const departmentName = (id) => departments.find((d) => d.id === id)?.name || "-";

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return staff;
    return staff.filter((s) => `${s.fullName} ${s.email} ${s.phone}`.toLowerCase().includes(q));
  }, [staff, query]);

  const rows = limit ? staff.slice(0, limit) : filtered;
  const closeModal = () => setModal({ open: false, member: null });

  const handleSubmit = async (values) => {
    if (modal.member) {
      await updateStaff(modal.member.id, values);
      setNotice(t("admin.updated"));
    } else {
      const tempPassword = await addStaff(values);
      setNotice(`${t("admin.createdFor")} ${values.fullName}. ${t("admin.tempPassword")}: ${tempPassword}`);
    }
    closeModal();
  };

  const columns = [
    {
      header: t("admin.table.name"),
      render: (s) => (
        <div className="flex items-center gap-3">
          <Avatar src={s.photo} name={s.fullName} />
          <div>
            <p className="font-bold">{s.fullName}</p>
            <p className="text-sm text-ink-muted">{s.email}</p>
          </div>
        </div>
      ),
    },
    { header: t("admin.table.contact"), render: (s) => <span className="tabular-nums">{s.phone}</span> },
    {
      header: t("admin.table.role"),
      render: (s) => <span className="rounded-lg bg-surface px-2.5 py-1 text-sm font-bold text-ink-soft">{roleLabel(s.role)}</span>,
    },
    { header: t("admin.table.department"), render: (s) => departmentName(s.departmentId) },
    {
      header: t("admin.table.status"),
      render: (s) => <Badge tone={s.status === "active" ? "success" : "neutral"}>{t(`admin.status.${s.status}`)}</Badge>,
    },
    {
      header: "",
      className: "text-end",
      render: (s) => (
        <Button variant="secondary" size="sm" fullWidth={false} onClick={() => setModal({ open: true, member: s })}>
          {t("admin.edit")}
        </Button>
      ),
    },
  ];

  return (
    <Card className="overflow-hidden">
      <SectionHeader icon={NAV_ICONS.staff} title={t("admin.staffAccounts")} count={loading ? null : staff.length}>
        {!limit && <SearchInput value={query} onChange={setQuery} placeholder={t("common.search")} className="w-full sm:w-64" />}
        {limit && staff.length > limit && (
          <Link to="/admin/staff" className="group flex items-center gap-1 text-sm font-bold text-brand-700 hover:underline">
            {t("admin.home.viewAll")}
            <svg viewBox="0 0 24 24" className="h-4 w-4 transition-transform group-hover:translate-x-1" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
          </Link>
        )}
        <Button fullWidth={false} size="sm" onClick={() => setModal({ open: true, member: null })}>
          + {t("admin.addStaff")}
        </Button>
      </SectionHeader>

      {error && <div className="px-6 pb-4"><Alert>{t("admin.loadError")}</Alert></div>}

      {notice && (
        <div className="px-6 pb-4">
          <Alert type="info">{notice}</Alert>
        </div>
      )}

      <DataTable
        columns={columns}
        rows={rows}
        loading={loading}
        loadingText={t("common.loading")}
        emptyText={query ? t("common.noMatches") : t("admin.empty")}
      />

      <StaffFormModal
        open={modal.open}
        member={modal.member}
        roles={roles}
        departments={departments}
        onClose={closeModal}
        onSubmit={handleSubmit}
      />
    </Card>
  );
}
