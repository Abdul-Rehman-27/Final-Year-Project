import Card from "../common/Card.jsx";

/**
 * Card used across the Medical history summary screen.
 * accent: teal top border + sentence-case heading (main cards) - count: small pill beside the heading - actions: right side of the header.
 */
export default function SummaryCard({ title, warning = false, accent = false, count, actions, className = "", children }) {
  const tone = warning ? "border-amber-400 bg-amber-50" : "bg-white";
  const top = accent ? "relative overflow-hidden before:absolute before:inset-x-0 before:top-0 before:h-1 before:bg-brand-gradient" : "";
  return (
    <Card className={`doctor-summary-card h-full p-5 sm:p-6 ${tone} ${top} ${className}`}>
      <div className="flex items-center justify-between gap-3">
        <h2 className={accent ? "text-lg font-bold" : "text-xs font-bold uppercase tracking-[.08em] text-ink-muted"}>{title}</h2>
        {count != null && <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-full bg-brand-tint px-2 text-sm font-bold text-brand-deep">{count}</span>}
        {actions}
      </div>
      <div className="mt-4 min-w-0">{children}</div>
    </Card>
  );
}
