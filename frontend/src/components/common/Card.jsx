/**
 * White rounded box used for stats, tables and forms.
 * `interactive` adds a lift-on-hover effect (use it for clickable cards).
 */
export default function Card({ children, className = "", interactive = false, ...props }) {
  return (
    <div
      className={`rounded-2xl border border-line/80 bg-white shadow-soft transition-all duration-300 ease-out
        ${interactive ? "hover:-translate-y-1 hover:border-brand-600/30 hover:shadow-lift" : ""} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
