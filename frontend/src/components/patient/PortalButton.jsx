/** Props: `variant`, `as`, `to`, and `fullWidth` control button or link presentation. */
export default function PortalButton({ as: Component = "button", variant = "primary", fullWidth = false, className = "", children, type = "button", ...props }) {
  const variants = {
    primary: "bg-brand-gradient text-white shadow-glow hover:-translate-y-0.5 hover:shadow-lift hover:brightness-110",
    onTealLight: "bg-white text-brand-deep shadow-lg shadow-black/10 hover:-translate-y-0.5 hover:bg-brand-50",
    onTealOutline: "border border-white/60 bg-white/5 text-white backdrop-blur hover:-translate-y-0.5 hover:bg-white/15",
    secondary: "border border-field bg-white text-ink shadow-sm hover:-translate-y-0.5 hover:border-brand-600/40 hover:bg-brand-50 hover:text-brand-deep",
  };
  return (
    <Component
      {...(Component === "button" ? { type } : {})}
      {...props}
      className={`inline-flex min-h-[44px] items-center justify-center gap-2 whitespace-nowrap rounded-xl px-[18px] text-[15px] font-bold transition-all duration-200 active:translate-y-0 active:scale-[.98] focus:outline-none focus:ring-2 focus:ring-brand-600 focus:ring-offset-2 disabled:pointer-events-none disabled:opacity-50 disabled:shadow-none ${fullWidth ? "w-full" : ""} ${variants[variant]} ${className}`}
    >
      {children}
    </Component>
  );
}
