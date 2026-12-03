const ICONS = {
  error: <path d="M12 8v5m0 3.5h.01M10.3 3.9 2.4 17.6A2 2 0 0 0 4.1 20.6h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />,
  info: <path d="M20 6 9 17l-5-5" />,
};

export default function Alert({ children, type = "error" }) {
  const isError = type === "error";
  const styles = isError
    ? "border-red-200 bg-red-50 text-red-700"
    : "border-brand-200 bg-brand-50 text-brand-800";
  return (
    <div
      role={isError ? "alert" : "status"}
      className={`flex animate-fade-up items-start gap-3 rounded-xl border border-s-4 px-4 py-3 text-sm ${styles} ${isError ? "border-s-red-500" : "border-s-brand-600"}`}
    >
      <svg viewBox="0 0 24 24" className="mt-0.5 h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {ICONS[isError ? "error" : "info"]}
      </svg>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
