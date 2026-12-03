/** Props: `columns` configures headings and `rows` provides matching object values. */
export default function PortalTable({ columns, rows }) {
  return (
    <div className="overflow-x-auto rounded-[14px] border border-divider">
      <table className="w-full border-collapse">
        <thead>
          <tr className="bg-surface">
            {columns.map((column) => <th key={column.key} scope="col" className="border-b border-line px-3 py-2.5 text-left text-[12px] font-bold uppercase tracking-[0.8px] text-ink-soft">{column.label}</th>)}
          </tr>
        </thead>
        <tbody className="stagger">
          {rows.map((row, rowIndex) => (
            <tr key={row.id || rowIndex} className="transition-colors hover:bg-brand-50/60">
              {columns.map((column) => <td key={column.key} className={`border-b border-divider px-3 py-3.5 text-[15px] text-ink ${column.bold ? "font-bold" : ""}`}>{row[column.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
