/**
 * Header row of a card: icon tile + title + count chip on one side, actions (search, buttons) on the other.
 */
export default function SectionHeader({ icon, title, count, children }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 p-6 pb-4">
      <div className="flex min-w-0 items-center gap-3">
        {icon && (
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-tint text-brand-700">
            {icon}
          </span>
        )}
        <h2 className="text-2xl font-black">{title}</h2>
        {count != null && (
          <span className="rounded-full bg-brand-tint px-2.5 py-0.5 text-sm font-bold tabular-nums text-brand-700">{count}</span>
        )}
      </div>
      {children && <div className="flex flex-wrap items-center gap-3">{children}</div>}
    </div>
  );
}
