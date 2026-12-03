/** Props: `tone` selects success, warning, neutral, or danger colours. */
export default function PortalBadge({ tone = "neutral", children }) {
  const tones = {
    success: { box: "bg-brand-tint text-brand-deep ring-brand-600/20", dot: "bg-brand-600" },
    warning: { box: "bg-[#FEF3C7] text-[#8A3F0A] ring-amber-500/25", dot: "bg-amber-500" },
    neutral: { box: "bg-[#EEF3F2] text-ink-soft ring-gray-300/50", dot: "bg-gray-400" },
    danger: { box: "bg-[#FEE2E2] text-[#991B1B] ring-red-500/20", dot: "bg-red-500" },
  };
  const style = tones[tone] || tones.neutral;
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 text-[13px] font-bold ring-1 ring-inset ${style.box}`}>
      <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
      {children}
    </span>
  );
}
