import { useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import Sidebar from "./Sidebar.jsx";

const MenuIcon = () => (
  <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d="M4 7h16M4 12h10M4 17h16" />
  </svg>
);

/**
 * Shared shell for every role's dashboard: sidebar + mobile top bar + page content.
 * Pass the role's menu as `navItems`; child routes render inside <Outlet />.
 */
export default function DashboardLayout({ navItems, portalLabel, userCard, topRight = null }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const closeMenu = () => setMenuOpen(false);
  const location = useLocation();

  return (
    <div className="relative min-h-screen bg-surface lg:flex">
      {/* Soft teal glow behind the content */}
      <div aria-hidden="true" className="pointer-events-none fixed inset-x-0 top-0 h-72 bg-gradient-to-b from-brand-100/50 to-transparent" />

      {/* Desktop sidebar */}
      <aside className="relative z-10 hidden w-64 shrink-0 border-e border-line/70 bg-white/90 backdrop-blur lg:sticky lg:top-0 lg:block lg:h-screen">
        <Sidebar items={navItems} portalLabel={portalLabel} userCard={userCard} />
      </aside>

      {/* Mobile sidebar (slides over the page) */}
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 animate-fade-in bg-ink/40 backdrop-blur-sm" onClick={closeMenu} aria-hidden="true" />
          <aside className="drawer-enter absolute inset-y-0 start-0 w-72 max-w-[85vw] bg-white shadow-modal">
            <Sidebar items={navItems} onNavigate={closeMenu} portalLabel={portalLabel} userCard={userCard} />
          </aside>
        </div>
      )}

      <div className="relative min-w-0 flex-1">
        <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line/60 bg-surface/80 px-4 py-3 backdrop-blur-md sm:px-8 lg:hidden">
          <button
            onClick={() => setMenuOpen(true)}
            aria-label="Open menu"
            className="rounded-xl border border-line bg-white p-2 text-ink shadow-sm transition-all hover:border-brand-600/40 hover:text-brand-700 active:scale-95"
          >
            <MenuIcon />
          </button>
          {topRight && <div className="flex items-center gap-2">{topRight}</div>}
        </div>
        {topRight && <div className="relative z-20 hidden justify-end px-8 pt-4 lg:flex">{topRight}</div>}

        <main className="relative px-4 pb-10 pt-4 sm:px-8 lg:pt-6">
          <div key={location.pathname} className="page-enter">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
