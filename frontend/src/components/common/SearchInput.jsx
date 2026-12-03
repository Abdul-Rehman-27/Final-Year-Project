/** Rounded search box with a magnifier icon and a clear (x) button. */
export default function SearchInput({ value, onChange, placeholder, label, className = "" }) {
  return (
    <div className={`relative ${className}`}>
      <svg viewBox="0 0 24 24" className="pointer-events-none absolute start-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.5-3.5" />
      </svg>
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={label || placeholder}
        className="w-full rounded-xl border border-line bg-surface/60 py-2.5 pe-9 ps-10 text-sm outline-none transition-all duration-200 placeholder:text-ink-muted/70 hover:border-brand-600/40 focus:border-brand-700 focus:bg-white focus:shadow-[0_0_0_4px_rgba(15,118,110,0.12)] [&::-webkit-search-cancel-button]:hidden"
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Clear search"
          className="absolute end-2 top-1/2 flex h-6 w-6 -translate-y-1/2 animate-fade-in items-center justify-center rounded-full text-ink-muted transition-colors hover:bg-brand-tint hover:text-brand-700"
        >
          <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true">
            <path d="M6 6l12 12M18 6 6 18" />
          </svg>
        </button>
      )}
    </div>
  );
}
