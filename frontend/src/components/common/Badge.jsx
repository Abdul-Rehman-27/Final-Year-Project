const TONES = {
  success: { box: "bg-brand-tint text-brand-800 ring-brand-600/20", dot: "bg-brand-600" },
  neutral: { box: "bg-gray-100 text-gray-600 ring-gray-300/50", dot: "bg-gray-400" },
  warning: { box: "bg-amber-100 text-amber-800 ring-amber-500/25", dot: "bg-amber-500" },
  danger: { box: "bg-red-100 text-red-700 ring-red-500/20", dot: "bg-red-500" },
};

/** Small rounded label, e.g. Active / Inactive. */
export default function Badge({ children, tone = "neutral" }) {
  const style = TONES[tone] || TONES.neutral;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-bold ring-1 ring-inset ${style.box}`}>
      <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
      {children}
    </span>
  );
}
