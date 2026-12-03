import { formatTime } from "../../utils/datetime.js";

/** Replace {key} placeholders in a translated string. */
export const fill = (text, values = {}) => Object.entries(values).reduce((out, [k, v]) => out.replaceAll(`{${k}}`, String(v)), text);

/** "2h 18m" / "18m" from milliseconds (rounded down, never below 1m). */
export function span(ms) {
  const m = Math.max(1, Math.floor(Math.abs(ms) / 60000));
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`;
}

/** Text for the pill on an awaiting-check-in row: "In 2h 18m" / "Due now" / "12m late". */
export function dueText(t, startsAt, nowMs) {
  const diff = Date.parse(startsAt) - nowMs;
  if (Math.abs(diff) < 60000) return t("reception.awaiting.dueNow");
  return diff > 0 ? fill(t("reception.awaiting.inTime"), { t: span(diff) }) : fill(t("reception.awaiting.late"), { t: span(diff) });
}

export const timeOf = (iso) => (iso ? formatTime(iso) : "—");

const PILL = {
  green: "bg-brand-tint text-brand-800 ring-brand-600/20",
  amber: "bg-amber-100 text-amber-800 ring-amber-500/25",
  red: "bg-red-100 text-red-700 ring-red-500/20",
  grey: "bg-gray-100 text-gray-600 ring-gray-300/50",
  blue: "bg-sky-100 text-sky-800 ring-sky-500/20",
};
const DOT = { green: "bg-brand-600", amber: "bg-amber-500", red: "bg-red-500", grey: "bg-gray-400", blue: "bg-sky-500" };
export function Pill({ tone = "green", children, className = "", dot = true }) {
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-bold ring-1 ring-inset ${PILL[tone]} ${className}`}>
      {dot && <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${DOT[tone]}`} />}
      {children}
    </span>
  );
}

/** Page title of a reception screen, with the gradient icon tile and optional actions on the right. */
export function RxHeader({ icon, title, subtitle, children }) {
  return (
    <header className="mb-6 flex animate-fade-up flex-wrap items-start justify-between gap-4">
      <div className="flex min-w-0 items-start gap-4">
        {icon && <span className="mt-1 hidden h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-brand-gradient text-white shadow-glow sm:flex">{icon}</span>}
        <div className="min-w-0">
          <h1 className="text-3xl font-black tracking-tight">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-ink-muted">{subtitle}</p>}
        </div>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  );
}

/** Small uppercase label used above filter controls. */
export function FieldLabel({ htmlFor, children }) {
  return <label htmlFor={htmlFor} className="mb-1 block text-[11px] font-bold uppercase tracking-[.08em] text-ink-muted">{children}</label>;
}

export const controlCls = "h-11 w-full rounded-xl border border-field bg-white px-3 text-sm text-ink shadow-sm outline-none transition-all hover:border-brand-600/40 focus:border-brand-700 focus:shadow-[0_0_0_4px_rgba(15,118,110,0.12)]";

/** Time chip: free (outline), booked/past (crossed out, disabled), selected (gradient). */
export function SlotChip({ slot, selected, onSelect }) {
  const free = slot.state === "free";
  return (
    <button
      type="button"
      disabled={!free}
      aria-pressed={selected}
      onClick={() => onSelect(slot.time)}
      title={free ? undefined : slot.state}
      className={`min-w-[64px] rounded-xl border-[1.5px] px-3 py-2 text-sm font-bold tabular-nums transition-all duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 focus-visible:ring-offset-2 ${
        selected
          ? "scale-105 border-transparent bg-brand-gradient text-white shadow-glow"
          : free
            ? "border-brand-700/50 bg-white text-brand-deep hover:-translate-y-0.5 hover:border-brand-700 hover:bg-brand-50 hover:shadow-soft active:scale-95"
            : "cursor-not-allowed border-line bg-surface text-ink-muted/60 line-through"
      }`}
    >
      {slot.time}
    </button>
  );
}

export const ICONS = {
  calendar: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M8 3v4M16 3v4M3 10h18M12 14v4M10 16h4" /></svg>,
  list: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 6h12M9 12h12M9 18h12" /><circle cx="4" cy="6" r="1" /><circle cx="4" cy="12" r="1" /><circle cx="4" cy="18" r="1" /></svg>,
  queue: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="10" cy="7" r="4" /><path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" /></svg>,
  clock: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></svg>,
  scan: <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3" /><path d="M7 12h10" /></svg>,
  plus: <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>,
};

export const RESULT_TONE = { checked_in: "green", already_checked_in: "amber", not_recognised: "red", not_today: "red", cancelled: "red", not_checkable: "red", ambiguous: "amber" };
