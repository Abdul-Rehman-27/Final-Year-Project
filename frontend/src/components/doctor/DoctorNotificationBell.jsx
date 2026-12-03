import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { doctorPortalService } from "../../services/doctorPortalService.js";
import { formatShort } from "../../utils/datetime.js";
import { notificationTarget } from "../../utils/doctorNotifications.js";
import Button from "../common/Button.jsx";

const POLL_MS = 60000;

/** In-app notification bell for the doctor: same look and behaviour as the patient bell; each item opens its appointment. */
export default function DoctorNotificationBell() {
  const { t, lang } = useLanguage();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [state, setState] = useState({ unread_count: 0, items: [] });
  const [failed, setFailed] = useState(false);
  const box = useRef(null);

  const load = useCallback(() => doctorPortalService.listNotifications().then((d) => { setState(d); setFailed(false); }).catch(() => setFailed(true)), []);
  useEffect(() => { load(); const id = setInterval(load, POLL_MS); return () => clearInterval(id); }, [load]);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    const onDown = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("keydown", onKey); document.addEventListener("mousedown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("mousedown", onDown); };
  }, [open]);

  const openItem = (n) => {
    if (!n.read_at) doctorPortalService.readNotification(n.id).then(load).catch(() => {});
    const to = notificationTarget(n);
    if (to) { setOpen(false); navigate(to); }
  };
  const markAll = () => doctorPortalService.readAllNotifications().then(load).catch(() => {});
  const count = state.unread_count;
  const title = t("doctor.notifications.title");

  return <div ref={box} className="relative">
    <button type="button" aria-label={`${title}${count ? ` (${count})` : ""}`} aria-expanded={open} onClick={() => { setOpen((v) => !v); if (!open) load(); }} className={`group relative flex h-11 w-11 items-center justify-center rounded-xl border bg-white shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-brand-600/40 hover:text-brand-700 active:scale-95 focus:outline-none focus:ring-2 focus:ring-brand-600 ${open ? "border-brand-600/40 text-brand-700" : "border-line text-ink"}`}>
      <svg viewBox="0 0 24 24" className={`h-5 w-5 origin-top transition-transform group-hover:rotate-12 ${count > 0 ? "animate-bell" : ""}`} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0" /></svg>
      {count > 0 && <span className="absolute -end-1.5 -top-1.5 flex min-h-[20px] min-w-[20px] animate-pulse-ring items-center justify-center rounded-full bg-brand-gradient px-1 text-[11px] font-bold text-white ring-2 ring-white">{count > 99 ? "99+" : count}</span>}
    </button>
    {open && <div role="dialog" aria-label={title} className="absolute end-0 top-12 z-30 w-[min(360px,calc(100vw-32px))] origin-top-right animate-scale-in rounded-2xl border border-line/80 bg-white p-3 shadow-modal">
      <div className="mb-2 flex items-center justify-between gap-3"><h2 className="text-[16px] font-bold">{title}</h2>{count > 0 && <Button variant="secondary" size="sm" fullWidth={false} onClick={markAll}>{t("doctor.notifications.markAll")}</Button>}</div>
      {failed && <p role="alert" className="py-2 text-sm text-ink-muted">{t("doctor.loadError")}</p>}
      {!failed && state.items.length === 0 && <p className="rounded-xl bg-surface py-6 text-center text-sm text-ink-muted">{t("doctor.notifications.empty")}</p>}
      <ul className="max-h-[360px] overflow-y-auto">{state.items.map((n) => <li key={n.id}><button type="button" onClick={() => openItem(n)} className={`mb-1 flex w-full items-start gap-2.5 rounded-xl px-3 py-3 text-start transition-colors hover:bg-brand-50 focus:outline-none focus:ring-2 focus:ring-brand-600 ${n.read_at ? "" : "bg-brand-50/70"}`}><span aria-hidden="true" className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.read_at ? "bg-transparent" : "bg-brand-600"}`} /><span className="min-w-0 flex-1"><p className={`text-[14px] ${n.read_at ? "" : "font-bold"}`}>{n.message}</p><p className="mt-0.5 text-[12px] text-ink-muted">{formatShort(n.created_at, lang)}</p></span></button></li>)}</ul>
    </div>}
  </div>;
}
