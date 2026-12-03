/** Props: `variant="slot"` and `selected` render an accessible appointment time toggle. */
export default function Chip({ variant = "suggest", selected = false, className = "", children, ...props }) {
  const slotClasses = selected
    ? "scale-105 border-transparent bg-brand-gradient px-3.5 text-[15px] text-white shadow-glow"
    : "border-brand-700/40 bg-brand-50 px-3.5 text-[15px] text-brand-deep hover:-translate-y-0.5 hover:border-brand-700 hover:bg-white hover:shadow-soft";
  const suggestClasses = "border-dashed border-brand-700/60 bg-brand-50 px-3.5 text-sm text-brand-deep hover:-translate-y-0.5 hover:border-solid hover:bg-brand-gradient hover:text-white hover:shadow-glow";
  return (
    <button
      type="button"
      {...(variant === "slot" ? { "aria-pressed": selected } : {})}
      {...props}
      className={`inline-flex min-h-[44px] items-center rounded-xl border-[1.5px] font-bold tabular-nums transition-all duration-200 active:scale-95 focus:outline-none focus:ring-2 focus:ring-brand-600 focus:ring-offset-2 ${variant === "slot" ? slotClasses : suggestClasses} ${className}`}
    >
      {children}
    </button>
  );
}
