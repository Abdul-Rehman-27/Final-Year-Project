import { useEffect, useState } from "react";
import Card from "./Card.jsx";

/** Counts a plain number up from 0 when the card appears; anything else is shown as it is. */
function useCountUp(value, duration = 900) {
  const target = typeof value === "number" ? value : /^\d+$/.test(String(value ?? "")) ? Number(value) : null;
  const [shown, setShown] = useState(target === null ? value : 0);

  useEffect(() => {
    if (target === null) {
      setShown(value);
      return undefined;
    }
    let frame;
    const start = performance.now();
    const tick = (now) => {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      setShown(Math.round(target * eased));
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, value, duration]);

  return shown;
}

/** Big number with a label, e.g. 24 / Doctors. Optional `icon` (svg element). */
export default function StatCard({ value, label, detail, icon }) {
  const shown = useCountUp(value);
  return (
    <Card interactive className="group relative overflow-hidden p-6">
      <span
        aria-hidden="true"
        className="pointer-events-none absolute -end-10 -top-10 h-32 w-32 rounded-full bg-brand-soft opacity-70 transition-transform duration-500 group-hover:scale-125"
      />
      <div className="relative flex items-start justify-between gap-3">
        <div>
          <p className="bg-brand-gradient bg-clip-text text-4xl font-black tabular-nums text-transparent">{typeof shown === "number" ? shown.toLocaleString("en-US") : shown}</p>
          <p className="mt-1 font-bold text-ink-muted">{label}</p>
        </div>
        {icon && (
          <span className="hidden h-11 w-11 shrink-0 items-center sm:flex justify-center rounded-xl bg-brand-tint text-brand-700 transition-transform duration-300 group-hover:rotate-6 group-hover:scale-110">
            {icon}
          </span>
        )}
      </div>
      {detail && <p className="relative mt-2 text-sm text-ink-muted">{detail}</p>}
      <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-1 origin-left scale-x-0 bg-brand-gradient transition-transform duration-500 group-hover:scale-x-100 rtl:origin-right" />
    </Card>
  );
}
