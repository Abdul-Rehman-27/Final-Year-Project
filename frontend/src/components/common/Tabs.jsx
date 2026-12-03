/** Simple tab bar. tabs = [{ id, label }]. The page decides what to show for the active id. */
export default function Tabs({ tabs, active, onChange, variant = "underline" }) {
  if (variant === "pill") {
    return (
      <div role="tablist" className="mb-6 flex gap-2 overflow-x-auto pb-1">
        {tabs.map((tab) => {
          const selected = tab.id === active;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => onChange(tab.id)}
              className={`whitespace-nowrap rounded-xl border px-[18px] py-2.5 text-[15px] font-bold transition-all duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 ${
                selected
                  ? "border-transparent bg-brand-gradient text-white shadow-glow"
                  : "border-line bg-white text-ink-muted hover:-translate-y-0.5 hover:border-brand-600/30 hover:text-brand-700"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <div role="tablist" className="mb-6 flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((tab) => {
        const selected = tab.id === active;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(tab.id)}
            className={`group relative whitespace-nowrap rounded-t-lg px-4 py-3 text-base font-bold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-600 ${
              selected ? "text-brand-700" : "text-ink-muted hover:bg-brand-50/60 hover:text-ink"
            }`}
          >
            {tab.label}
            <span
              aria-hidden="true"
              className={`absolute inset-x-2 -bottom-px h-[3px] rounded-full bg-brand-gradient transition-transform duration-300 ${
                selected ? "scale-x-100" : "scale-x-0 group-hover:scale-x-50"
              }`}
            />
          </button>
        );
      })}
    </div>
  );
}
