import { useMemo, useState } from "react";

import { useLanguage } from "../../../context/LanguageContext.jsx";
import Alert from "../../common/Alert.jsx";
import Button from "../../common/Button.jsx";
import Card from "../../common/Card.jsx";

/**
 * Benchmark tab > "Clinical summarizer patients": the admin ticks the patients the summarizer is scored on and sets how
 * many of them are evaluated. The choice is used by the next evaluation run started from the Results tab.
 */
export default function SummarizerPatientsCard({ patients, loading, selectedIds, setSelectedIds, limit, setLimit }) {
  const { t } = useLanguage();
  const [search, setSearch] = useState("");
  const cap = Number(limit) > 0 ? Number(limit) : null;
  const selected = useMemo(() => new Set(selectedIds), [selectedIds]);
  const visible = useMemo(() => {
    const s = search.trim().toLowerCase();
    return patients.filter((p) => !s || `${p.name} ${p.email} ${p.id}`.toLowerCase().includes(s));
  }, [patients, search]);

  const toggle = (id) => {
    if (selected.has(id)) return setSelectedIds(selectedIds.filter((x) => x !== id));
    if (cap && selectedIds.length >= cap) return;
    setSelectedIds([...selectedIds, id]);
  };
  const selectAll = () => {
    const merged = [...selectedIds, ...visible.map((p) => p.id).filter((id) => !selected.has(id))];
    setSelectedIds(cap ? merged.slice(0, cap) : merged);
  };
  const changeLimit = (value) => {
    const clean = value.replace(/\D/g, "").slice(0, 3);
    setLimit(clean);
    const next = Number(clean);
    if (next > 0 && selectedIds.length > next) setSelectedIds(selectedIds.slice(0, next));
  };
  const atCap = cap && selectedIds.length >= cap;

  return (
    <Card className="mb-6 p-6">
      <h2 className="text-xl font-black">{t("admin.evaluation.summarizerPatients.title")}</h2>
      <p className="mb-4 text-ink-muted">{t("admin.evaluation.summarizerPatients.hint")}</p>

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="text-sm font-bold">
          {t("admin.evaluation.summarizerPatients.limit")}
          <input
            type="text"
            inputMode="numeric"
            dir="ltr"
            value={limit}
            onChange={(e) => changeLimit(e.target.value)}
            placeholder={t("admin.evaluation.summarizerPatients.noLimit")}
            className="mt-1 block w-44 rounded-xl border border-line bg-white px-4 py-3 font-normal outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-700/20"
          />
        </label>
        <div className="min-w-[12rem] flex-1">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("admin.evaluation.summarizerPatients.search")}
            aria-label={t("admin.evaluation.summarizerPatients.search")}
            className="w-full rounded-xl border border-line bg-white px-4 py-3 outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-700/20"
          />
        </div>
        <Button variant="secondary" size="sm" fullWidth={false} className="mb-1" onClick={selectAll} disabled={!visible.length}>
          {t("admin.evaluation.summarizerPatients.selectAll")}
        </Button>
        <Button variant="secondary" size="sm" fullWidth={false} className="mb-1" onClick={() => setSelectedIds([])} disabled={!selectedIds.length}>
          {t("admin.evaluation.summarizerPatients.deselectAll")}
        </Button>
      </div>

      <p className="mb-3 text-sm text-ink-muted">
        {t("admin.evaluation.summarizerPatients.selected")}{" "}
        <span dir="ltr" className="inline-block font-bold">{selectedIds.length}{cap ? ` / ${cap}` : ""}</span>
      </p>
      {atCap && <div className="mb-3"><Alert type="info">{t("admin.evaluation.summarizerPatients.capReached")}</Alert></div>}

      <div className="max-h-80 overflow-y-auto rounded-xl border border-line">
        {loading ? (
          <p className="p-4 text-ink-muted">{t("common.loading")}</p>
        ) : !visible.length ? (
          <p className="p-4 text-ink-muted">{t("admin.evaluation.summarizerPatients.empty")}</p>
        ) : (
          <ul className="divide-y divide-line">
            {visible.map((p) => {
              const checked = selected.has(p.id);
              const blocked = !checked && atCap;
              return (
                <li key={p.id}>
                  <label className={`flex items-center gap-3 px-4 py-3 ${blocked ? "opacity-50" : "cursor-pointer hover:bg-surface"}`}>
                    <input type="checkbox" checked={checked} disabled={blocked} onChange={() => toggle(p.id)} className="h-4 w-4 accent-brand-700" />
                    <span className="flex-1">
                      <span className="font-bold">{p.name}</span>
                      <span dir="ltr" className="ms-2 text-sm text-ink-muted">#{p.id} · {p.email}</span>
                    </span>
                    <span className="text-sm text-ink-muted">
                      {t("admin.evaluation.summarizerPatients.rx")} <span dir="ltr">{p.prescriptions}</span> ·{" "}
                      {t("admin.evaluation.summarizerPatients.reports")} <span dir="ltr">{p.reports}</span> ·{" "}
                      {t("admin.evaluation.summarizerPatients.allergies")} <span dir="ltr">{p.allergies}</span>
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Card>
  );
}
