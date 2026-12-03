const VARIANTS = {
  primary:
    "bg-brand-gradient text-white shadow-glow hover:-translate-y-0.5 hover:shadow-lift hover:brightness-110 active:translate-y-0 active:scale-[.98]",
  secondary:
    "border border-line bg-white text-ink shadow-sm hover:-translate-y-0.5 hover:border-brand-600/40 hover:bg-brand-50 hover:text-brand-700 active:translate-y-0 active:scale-[.98]",
  danger:
    "bg-gradient-to-br from-red-500 to-red-700 text-white shadow-[0_8px_22px_-8px_rgba(220,38,38,.6)] hover:-translate-y-0.5 hover:brightness-110 active:translate-y-0 active:scale-[.98]",
  dangerOutline:
    "border border-red-200 bg-white text-red-700 hover:-translate-y-0.5 hover:border-red-300 hover:bg-red-50 active:translate-y-0 active:scale-[.98]",
};

const SIZES = {
  md: "rounded-xl px-5 py-3.5 text-base",
  sm: "rounded-lg px-4 py-2 text-sm",
};

/** variant: "primary" | "secondary" | "danger" | "dangerOutline" - size: "md" | "sm" - fullWidth: stretch to the container. */
export default function Button({
  children,
  loading = false,
  disabled,
  variant = "primary",
  size = "md",
  fullWidth = true,
  className = "",
  ...props
}) {
  return (
    <button
      type="button"
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`group relative inline-flex items-center justify-center gap-2 overflow-hidden font-bold
        transition-all duration-200 ease-out
        focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 focus-visible:ring-offset-2
        disabled:pointer-events-none disabled:opacity-60 disabled:shadow-none
        ${VARIANTS[variant]} ${SIZES[size]} ${fullWidth ? "w-full" : ""} ${className}`}
      {...props}
    >
      {loading && (
        <svg className="h-5 w-5 animate-spin" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" className="opacity-25" />
          <path d="M4 12a8 8 0 018-8" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
        </svg>
      )}
      {children}
    </button>
  );
}
