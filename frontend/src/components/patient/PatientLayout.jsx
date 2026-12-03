import { useState } from "react";
import { Outlet, useLocation, useMatch } from "react-router-dom";
import { PATIENT_NAV } from "../../config/patientNav.js";
import NotificationBell from "./NotificationBell.jsx";
import PatientSidebar from "./PatientSidebar.jsx";

const MenuButton = ({ onClick, className = "" }) => (
  <button
    type="button"
    onClick={onClick}
    aria-label="Open menu"
    className={`flex h-11 w-11 items-center justify-center rounded-xl border border-line bg-white text-ink shadow-sm transition-all hover:border-brand-600/40 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600 active:scale-95 lg:hidden ${className}`}
  >
    <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
      <path d="M4 7h16M4 12h10M4 17h16" />
    </svg>
  </button>
);

export default function PatientLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const closeMenu = () => setMenuOpen(false);
  const location = useLocation();
  // The Medical assistant page is full-bleed - no page padding or max-width, it fills the whole area next to the sidebar
  // and the chat scrolls inside it. Every other patient page keeps the normal padded layout.
  const isChat = Boolean(useMatch("/patient/assistant"));

  return (
    <div className={`relative bg-surface font-portal text-[15px] text-ink lg:flex ${isChat ? "h-screen min-h-[480px] overflow-hidden supports-[height:100dvh]:h-dvh" : "min-h-screen"}`}>
      {!isChat && <div aria-hidden="true" className="pointer-events-none fixed inset-x-0 top-0 h-72 bg-gradient-to-b from-brand-100/50 to-transparent" />}

      <aside className="relative z-10 hidden w-[244px] shrink-0 border-e border-line/70 bg-white/90 backdrop-blur lg:sticky lg:top-0 lg:block lg:h-screen">
        <PatientSidebar items={PATIENT_NAV} />
      </aside>

      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button type="button" className="absolute inset-0 animate-fade-in cursor-default bg-ink/40 backdrop-blur-sm" onClick={closeMenu} aria-label="Close menu" />
          <aside className="drawer-enter absolute inset-y-0 start-0 w-[264px] max-w-[85vw] bg-white shadow-modal">
            <PatientSidebar items={PATIENT_NAV} onNavigate={closeMenu} />
          </aside>
        </div>
      )}

      {isChat ? (
        <div className="relative h-full min-w-0 flex-1">
          <Outlet />
          <MenuButton onClick={() => setMenuOpen(true)} className="absolute start-3 top-3 z-10" />
          <div className="absolute end-3 top-3 z-10 lg:end-6"><NotificationBell /></div>
        </div>
      ) : (
        <div className="relative min-w-0 flex-1">
          <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line/60 bg-surface/80 px-4 py-3 backdrop-blur-md lg:hidden">
            <MenuButton onClick={() => setMenuOpen(true)} />
            <NotificationBell />
          </div>
          <main className="min-w-0 px-4 pb-10 pt-7 lg:px-9">
            <div className="mx-auto max-w-[1120px]">
              <div className="mb-3 hidden justify-end lg:flex"><NotificationBell /></div>
              <div key={location.pathname} className="page-enter">
                <Outlet />
              </div>
            </div>
          </main>
        </div>
      )}
    </div>
  );
}
