import { memo, useCallback, useEffect, useState } from "react";

import Badge from "../common/Badge.jsx";
import Button from "../common/Button.jsx";
import Card from "../common/Card.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { chatbotAdminService } from "../../services/chatbotAdminService.js";

const TONE = { up: "success", degraded: "warning", down: "danger", unknown: "neutral" };
const DOT = { up: "bg-emerald-500", degraded: "bg-amber-500", down: "bg-red-500", unknown: "bg-gray-300" };
const OVERALL_BG = { operational: "border-emerald-200 bg-emerald-50", degraded: "border-amber-200 bg-amber-50", down: "border-red-200 bg-red-50" };
const POLL_MS = 10000;

function duration(seconds, t) {
  const d = Math.floor(seconds / 86400), h = Math.floor((seconds % 86400) / 3600), m = Math.floor((seconds % 3600) / 60);
  if (d) return `${d}${t("admin.knowledgeBase.systemHealth.d")} ${h}${t("admin.knowledgeBase.systemHealth.h")}`;
  if (h) return `${h}${t("admin.knowledgeBase.systemHealth.h")} ${m}${t("admin.knowledgeBase.systemHealth.m")}`;
  return `${m}${t("admin.knowledgeBase.systemHealth.m")}`;
}

// Short facts shown under each service's status.
function facts(component, t) {
  const k = (key) => t(`admin.knowledgeBase.systemHealth.${key}`);
  const d = component.detail || {};
  const rows = [];
  if (component.id === "api") {
    if (d.uptime_seconds != null) rows.push([k("uptime"), duration(d.uptime_seconds, t)]);
    if (d.version) rows.push([k("version"), d.version]);
  } else if (component.id === "database") {
    if (d.version) rows.push([k("version"), `PostgreSQL ${d.version}`]);
    else if (d.dialect) rows.push([k("engine"), d.dialect]);
    if (d.size_mb != null) rows.push([k("size"), `${d.size_mb} MB`]);
    if (d.connections != null) rows.push([k("connections"), String(d.connections)]);
  } else if (component.id === "vector") {
    if (d.total_vectors != null) rows.push([k("vectors"), String(d.total_vectors)]);
    (d.collections || []).forEach((c) => rows.push([c.name, String(c.count)]));
  }
  return rows;
}

function reason(component, t) {
  const d = component.detail || {};
  const key = d.reason || d.error;
  if (!key || component.status === "up") return null;
  const label = t(`admin.knowledgeBase.systemHealth.reasons.${key}`);
  return label.startsWith("admin.knowledgeBase") ? String(key) : label;
}

const ComponentCard = memo(function ComponentCard({ component, t }) {
  const k = (key) => t(`admin.knowledgeBase.systemHealth.${key}`);
  const rows = facts(component, t);
  const why = reason(component, t);
  return (
    <Card interactive className="p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <span className="relative flex h-3 w-3 shrink-0">
            {component.status === "up" && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />}
            {component.status === "down" && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-red-400 opacity-60" />}
            <span className={`relative inline-flex h-3 w-3 rounded-full ${DOT[component.status] || DOT.unknown}`} />
          </span>
          <h3 className="font-black">{component.name}</h3>
        </div>
        <Badge tone={TONE[component.status] || "neutral"}>{k(`status.${component.status}`)}</Badge>
      </div>
      <p dir="ltr" className="mt-3 text-sm text-ink-muted">
        {k("latency")}: <b className="text-ink">{component.latency_ms != null ? `${component.latency_ms} ms` : "—"}</b>
        {component.uptime_24h != null && <> · {k("uptime24")}: <b className="text-ink">{component.uptime_24h}%</b></>}
      </p>
      {why && <p className="mt-2 text-sm font-bold text-red-700">{why}</p>}
      {rows.length > 0 && (
        <dl className="mt-3 space-y-1 text-sm">
          {rows.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-3"><dt className="text-ink-muted">{label}</dt><dd dir="ltr" className="font-bold">{value}</dd></div>
          ))}
        </dl>
      )}
      <div className="mt-4 flex gap-0.5" dir="ltr" aria-label={k("recentChecks")} title={k("recentChecks")}>
        {(component.recent || []).map((status, index) => <span key={index} title={k(`status.${status}`)} className={`h-4 w-1.5 origin-bottom rounded-sm transition-transform duration-150 hover:scale-y-150 ${DOT[status] || DOT.unknown}`} />)}
        {!component.recent?.length && <span className="text-xs text-ink-muted">{k("noHistory")}</span>}
      </div>
      {component.last_incident_at && <p className="mt-2 text-xs text-ink-muted">{k("lastIncident")}: <bdi dir="ltr">{new Date(component.last_incident_at).toLocaleString()}</bdi></p>}
    </Card>
  );
});

/** Live status of the backend, PostgreSQL, the assistant service and the vector database. Polls every 10 s. */
export default function SystemHealthPanel() {
  const { t } = useLanguage();
  const k = (key) => t(`admin.knowledgeBase.systemHealth.${key}`);
  const [data, setData] = useState(null);
  const [unreachable, setUnreachable] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      setData(await chatbotAdminService.getSystemHealth());
      setUnreachable(false);
    } catch {
      setUnreachable(true);   // the portal API itself did not answer
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") load(); }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const overall = unreachable ? "down" : data?.overall;
  return (
    <section className="mb-8" aria-label={k("title")}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-black">{k("title")}</h2>
          <p className="text-sm text-ink-muted">{k("subtitle")}</p>
        </div>
        <Button size="sm" variant="secondary" fullWidth={false} loading={busy} onClick={load}>{t("admin.knowledgeBase.refresh")}</Button>
      </div>

      {overall && (
        <div className={`mb-4 flex animate-fade-up flex-wrap items-center gap-3 rounded-2xl border p-4 ${OVERALL_BG[overall]}`} role="status">
          <span className={`h-3 w-3 rounded-full ${overall === "operational" ? "bg-emerald-500" : overall === "degraded" ? "bg-amber-500" : "bg-red-500"}`} />
          <b>{k(unreachable ? "apiUnreachable" : `overall.${overall}`)}</b>
          {data && !unreachable && <span className="text-sm text-ink-muted">{k("checkedAt")} <bdi dir="ltr">{new Date(data.checked_at).toLocaleTimeString()}</bdi></span>}
          {unreachable && data && <span className="text-sm text-ink-muted">{k("showingLast")}</span>}
        </div>
      )}

      {!data ? (
        unreachable ? null : <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 4 }, (_, i) => <div key={i} className="skeleton h-40 rounded-2xl" />)}</div>
      ) : (
        <div className="stagger grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {data.components.map((component) => <ComponentCard key={component.id} component={component} t={t} />)}
        </div>
      )}
    </section>
  );
}
