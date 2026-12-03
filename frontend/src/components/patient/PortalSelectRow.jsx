/** Props: title, subtitle, badge, selected, and onSelect describe a selectable summary row. */
export default function PortalSelectRow({ title, subtitle, badge, selected, onSelect }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={`group relative flex w-full items-center justify-between gap-3 overflow-hidden rounded-[14px] p-3.5 text-left transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-brand-600 ${
        selected ? "bg-brand-tint shadow-soft" : "bg-transparent hover:translate-x-0.5 hover:bg-brand-50"
      }`}
    >
      <span aria-hidden="true" className={`absolute inset-y-2 start-0 w-1 rounded-full bg-brand-gradient transition-transform duration-300 ${selected ? "scale-y-100" : "scale-y-0"}`} />
      <span className="min-w-0 ps-1">
        <span className={`block truncate text-[15px] font-bold ${selected ? "text-brand-deep" : "text-ink"}`}>{title}</span>
        <span className="block truncate text-sm text-ink-soft">{subtitle}</span>
      </span>
      {badge}
    </button>
  );
}
