export default function ConnectedPill({ t, status }) {
  const label = !status.checked ? t("checking") : status.connected ? t("connected") : t("disconnected");
  const tone = status.connected ? "bg-brand-tint text-brand-800" : status.checked ? "bg-amber-100 text-amber-900" : "bg-slate-100 text-ink-muted";
  // NEW (layout): below 640px only a coloured dot is drawn so the header never overflows; the label stays available to screen readers.
  return (
    <span title={label} className={`inline-flex shrink-0 items-center gap-2 rounded-full px-3 py-1.5 text-[13px] font-bold ${tone}`}>
      <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-current sm:hidden" />
      <span className="sr-only sm:not-sr-only">{label}</span>
    </span>
  );
}
