/** Label + control + error message, shared by Input / Select / PasswordInput. */
export const controlClass = (error) =>
  `w-full rounded-xl border bg-white px-4 py-3 text-base text-ink outline-none shadow-sm transition-all duration-200
   hover:border-brand-600/40
   focus:border-brand-700 focus:bg-white focus:shadow-[0_0_0_4px_rgba(15,118,110,0.12)]
   disabled:cursor-not-allowed disabled:bg-surface disabled:opacity-70
   ${error ? "border-red-400 bg-red-50/30 focus:border-red-500 focus:shadow-[0_0_0_4px_rgba(239,68,68,0.12)]" : "border-line"}`;

export default function FieldShell({ id, label, error, optional, optionalText, children }) {
  return (
    <div className="group/field">
      {label && (
        <label htmlFor={id} className="mb-1.5 block text-sm font-bold transition-colors group-focus-within/field:text-brand-700">
          {label}
          {optional && (
            <span className="ms-1 text-sm font-normal text-ink-muted">({optionalText})</span>
          )}
        </label>
      )}
      {children}
      {error && (
        <p id={`${id}-error`} role="alert" className="mt-1.5 flex animate-fade-in items-center gap-1.5 text-sm text-red-600">
          <svg viewBox="0 0 24 24" className="h-4 w-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            <circle cx="12" cy="12" r="9" />
            <path d="M12 8v4m0 4h.01" />
          </svg>
          {error}
        </p>
      )}
    </div>
  );
}
