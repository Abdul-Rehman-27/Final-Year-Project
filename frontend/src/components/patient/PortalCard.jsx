/** Props: `className` adds layout styles to the card; `interactive` lifts it on hover. */
export default function PortalCard({ className = "", interactive = false, children }) {
  return (
    <section
      className={`rounded-[18px] border border-line/80 bg-white p-[22px] shadow-soft transition-all duration-300 ${
        interactive ? "hover:-translate-y-1 hover:border-brand-600/30 hover:shadow-lift" : ""
      } ${className}`}
    >
      {children}
    </section>
  );
}
