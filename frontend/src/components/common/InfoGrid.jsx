export default function InfoGrid({ items = [], cols = 3, className = "" }) {
  const grid = cols === 2 ? "sm:grid-cols-2" : cols === 4 ? "sm:grid-cols-2 xl:grid-cols-4" : "sm:grid-cols-2 lg:grid-cols-3";
  return (
    <div className={`stagger grid gap-3 rounded-2xl bg-surface p-3 ${grid} ${className}`}>
      {items.map(({ label, value, dir }, i) => (
        <div
          key={`${label}-${i}`}
          className="min-w-0 rounded-xl border border-transparent bg-white/70 px-4 py-3 transition-all duration-200 hover:border-brand-600/20 hover:bg-white hover:shadow-soft"
        >
          <p className="text-xs font-bold uppercase tracking-[.08em] text-ink-muted">{label}</p>
          <p dir={dir} className="mt-1 break-words text-[17px] font-bold">{value ?? "—"}</p>
        </div>
      ))}
    </div>
  );
}
