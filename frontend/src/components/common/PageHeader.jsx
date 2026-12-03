/**
 * Page title + optional subtitle at the top of a dashboard page.
 * `icon` (svg element) is shown in a tinted tile next to the title.
 * (`showLanguage` is still accepted by older pages but no longer does anything - the UI is English only.)
 */
// eslint-disable-next-line no-unused-vars
export default function PageHeader({ title, subtitle, actions, icon, showLanguage }) {
  return (
    <div className="mb-7 animate-fade-up">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-4">
          {icon && (
            <span className="mt-1 hidden h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-brand-gradient text-white shadow-glow sm:flex">
              {icon}
            </span>
          )}
          <div className="min-w-0">
            <h1 className="text-3xl font-black tracking-tight sm:text-4xl">{title}</h1>
            <span aria-hidden="true" className="mt-2 block h-1 w-12 rounded-full bg-brand-gradient" />
            {subtitle && <p className="mt-2 text-ink-muted">{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="flex shrink-0 items-center gap-3">{actions}</div>}
      </div>
    </div>
  );
}
