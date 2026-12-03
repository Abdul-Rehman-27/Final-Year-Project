/** Props: `tabs`, `active`, and `onChange` control the selected tab (segmented control with a sliding highlight). */
export default function PillTabs({ tabs, active, onChange }) {
  const index = Math.max(0, tabs.findIndex((tab) => tab.id === active));
  return (
    <div className="relative inline-grid rounded-2xl border border-line bg-white p-1 shadow-soft" style={{ gridTemplateColumns: `repeat(${tabs.length}, minmax(0, 1fr))` }} role="tablist">
      <span
        aria-hidden="true"
        className="absolute inset-y-1 start-1 rounded-xl bg-brand-gradient shadow-glow transition-transform duration-300 ease-out"
        style={{ width: `calc((100% - 0.5rem) / ${tabs.length})`, transform: `translateX(${index * 100}%)` }}
      />
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={active === tab.id}
          onClick={() => onChange(tab.id)}
          className={`relative z-10 min-h-[40px] whitespace-nowrap rounded-xl px-[18px] text-[15px] font-bold transition-colors duration-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 ${
            active === tab.id ? "text-white" : "text-ink-soft hover:text-brand-deep"
          }`}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
