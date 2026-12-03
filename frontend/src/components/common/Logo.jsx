/** Careon mark + name. `tagline` (optional) is shown in small text under the name. */
export default function Logo({ name, tagline, light = false }) {
  return (
    <div className="group flex items-center gap-3">
      <span
        className={`relative flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-transform duration-300 group-hover:rotate-6 group-hover:scale-105 ${
          light ? "bg-white shadow-lg shadow-black/10" : "bg-brand-gradient shadow-glow"
        }`}
        aria-hidden="true"
      >
        <svg viewBox="0 0 24 24" className={`h-6 w-6 ${light ? "text-brand-700" : "text-white"}`} fill="currentColor">
          <path d="M10 4h4v6h6v4h-6v6h-4v-6H4v-4h6z" />
        </svg>
      </span>
      <span className="min-w-0 leading-tight">
        <span className={`block text-xl font-black tracking-tight ${light ? "text-white" : "text-brand-700"}`}>{name}</span>
        {tagline && <span className={`mt-0.5 block text-[11px] font-semibold leading-snug ${light ? "text-white/75" : "text-ink-muted"}`}>{tagline}</span>}
      </span>
    </div>
  );
}
