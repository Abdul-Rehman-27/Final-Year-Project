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
  green: "bg-brand-tint text-brand-800",
  amber: "bg-amber-100 text-amber-800",
  red: "bg-red-100 text-red-700",
  grey: "bg-gray-100 text-gray-600",
};
export function Pill({ tone = "green", children, className = "" }) {
  return <span className={`inline-block whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-bold ${PILL[tone]} ${className}`}>{children}</span>;
}

export const RESULT_TONE = { checked_in: "green", already_checked_in: "amber", not_recognised: "red", not_today: "red", cancelled: "red", not_checkable: "red", ambiguous: "amber" };
