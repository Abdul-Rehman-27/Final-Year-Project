/**
 * Simple reusable table.
 * columns: [{ header: "Name", render: (row) => row.name, className?: "text-end" }]
 */
export default function DataTable({ columns, rows, rowKey = "id", loading, loadingText, emptyText, dense = false, onRowClick }) {
  const cell = dense ? "px-2 py-3" : "px-6 py-4";

  if (loading) {
    return (
      <div className="space-y-3 px-6 py-6" role="status" aria-live="polite">
        <span className="sr-only">{loadingText}</span>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="flex items-center gap-4" aria-hidden="true">
            <div className="skeleton h-9 w-9 rounded-full" />
            <div className="skeleton h-4 flex-1" style={{ maxWidth: `${70 - i * 10}%` }} />
            <div className="skeleton h-4 w-20" />
          </div>
        ))}
      </div>
    );
  }

  if (!rows.length) {
    return (
      <div className="flex animate-fade-in flex-col items-center justify-center gap-3 px-6 py-12 text-center">
        <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-soft text-brand-700">
          <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M3 7l9-4 9 4-9 4-9-4z" />
            <path d="M3 12l9 4 9-4M3 17l9 4 9-4" />
          </svg>
        </span>
        <p className="text-ink-muted">{emptyText}</p>
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[44rem] text-start">
        <thead>
          <tr className="border-b border-line bg-surface/70 text-xs uppercase tracking-[.06em] text-ink-muted">
            {columns.map((col, i) => (
              <th key={i} className={`${dense ? "px-2" : "px-6"} py-3 text-start font-bold ${col.className || ""}`}>
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="stagger">
          {rows.map((row) => (
            <tr
              key={row[rowKey]}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              onKeyDown={onRowClick ? (e) => { if (e.key === "Enter") onRowClick(row); } : undefined}
              tabIndex={onRowClick ? 0 : undefined}
              className={`border-b border-divider transition-colors last:border-0 hover:bg-brand-50/60 ${
                onRowClick ? "cursor-pointer focus:bg-brand-50 focus:outline-none [&>td:first-child]:hover:text-brand-700" : ""
              }`}
            >
              {columns.map((col, i) => (
                <td key={i} className={`${cell} transition-colors ${col.className || ""}`}>
                  {col.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
