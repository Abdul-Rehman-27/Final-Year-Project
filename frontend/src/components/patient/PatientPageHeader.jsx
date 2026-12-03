/** Props: `title` and `subtitle` identify the current patient page; `icon` (svg) and `actions` are optional. */
export default function PatientPageHeader({ title, subtitle, icon, actions }) {
  return (
    <header className="mb-[22px] flex animate-fade-up flex-wrap items-start justify-between gap-4">
      <div className="flex min-w-0 items-start gap-4">
        {icon && <span className="mt-0.5 hidden h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-brand-gradient text-white shadow-glow sm:flex">{icon}</span>}
        <div className="min-w-0">
          <h1 className="text-[30px] font-bold tracking-[-0.5px] text-ink">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-ink-soft">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-3">{actions}</div>}
    </header>
  );
}
