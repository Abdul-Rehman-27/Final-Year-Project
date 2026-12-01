import { useEffect, useRef, useState } from "react";
import { parseDate } from "../hooks/useChat";
import { CloseIcon, DotsIcon, PencilIcon, PlusIcon, TrashIcon } from "./Icons";

// ChatGPT-style history: New chat button, chats grouped Today / Yesterday / Previous 7 days / Older (newest first).
// Each chat has a "..." menu with Rename and Delete. This is the chat's own sidebar; the portal's navigation is not touched.
const DAY = 86400000;
const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();

function groupOf(date, now) {
  if (!date) return "older";
  const days = Math.round((startOfDay(now) - startOfDay(date)) / DAY);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : days <= 7 ? "last7" : "older";
}

function Row({ t, item, active, busy, onSelect, onRename, onDelete }) {
  const [menu, setMenu] = useState(false);
  const [mode, setMode] = useState("view");      // view | rename | delete
  const [name, setName] = useState("");
  const rootRef = useRef(null);
  const title = item.title && item.title !== "New conversation" ? item.title : t("untitled");

  useEffect(() => {
    if (!menu) return undefined;
    const close = (event) => { if (!rootRef.current?.contains(event.target)) setMenu(false); };
    const esc = (event) => { if (event.key === "Escape") setMenu(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [menu]);

  const saveName = async () => {
    const next = name.trim();
    setMode("view");
    if (next && next !== title) await onRename(item.id, next);
  };

  if (mode === "rename") {
    return (
      <li className="px-1">
        <input autoFocus value={name} maxLength={160} aria-label={t("renameLabel")} onChange={(event) => setName(event.target.value)} onFocus={(event) => event.target.select()}
          onKeyDown={(event) => { if (event.key === "Enter") saveName(); if (event.key === "Escape") setMode("view"); }} onBlur={saveName}
          className="h-10 w-full rounded-lg border border-brand-600 bg-white px-3 text-[14px] outline-none ring-2 ring-brand-100" />
      </li>
    );
  }
  if (mode === "delete") {
    return (
      <li className="rounded-xl border border-red-200 bg-red-50 p-3" role="alertdialog" aria-label={t("deleteTitle")}>
        <p className="text-[14px] font-bold text-red-800">{t("deleteTitle")}</p>
        <p className="mt-0.5 text-[13px] text-red-800/80">{t("deleteBody")}</p>
        <div className="mt-2 flex gap-2">
          <button type="button" autoFocus onClick={() => onDelete(item.id)} className="rounded-lg bg-red-600 px-3 py-1.5 text-[13px] font-bold text-white hover:bg-red-700">{t("delete")}</button>
          <button type="button" onClick={() => setMode("view")} className="rounded-lg border border-red-200 bg-white px-3 py-1.5 text-[13px] font-bold text-red-800">{t("cancel")}</button>
        </div>
      </li>
    );
  }
  return (
    <li ref={rootRef} className="group relative">
      <button type="button" onClick={() => onSelect(item.id)} disabled={busy} aria-current={active ? "true" : undefined} title={title}
        className={`block w-full truncate rounded-xl py-2.5 pe-10 ps-3 text-start text-[14px] leading-5 transition-colors focus:outline-none focus:ring-2 focus:ring-brand-600 disabled:opacity-60 ${active ? "bg-brand-tint font-bold text-brand-800" : "text-ink hover:bg-surface"}`}>
        {title}
      </button>
      <button type="button" aria-label={`${t("chatMenu")}: ${title}`} aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((open) => !open)}
        className={`absolute end-1.5 top-1/2 grid h-7 w-7 -translate-y-1/2 place-items-center rounded-lg text-ink-soft transition-opacity hover:bg-line/60 focus:opacity-100 focus:outline-none focus:ring-2 focus:ring-brand-600 ${menu || active ? "opacity-100" : "opacity-0 group-hover:opacity-100"}`}>
        <DotsIcon />
      </button>
      {menu && (
        <div role="menu" className="absolute end-1 top-full z-20 mt-1 w-40 overflow-hidden rounded-xl border border-line bg-white py-1 shadow-lg">
          <button type="button" role="menuitem" onClick={() => { setMenu(false); setName(title); setMode("rename"); }} className="flex w-full items-center gap-2 px-3 py-2 text-start text-[14px] text-ink hover:bg-surface"><PencilIcon width={16} height={16} />{t("rename")}</button>
          <button type="button" role="menuitem" onClick={() => { setMenu(false); setMode("delete"); }} className="flex w-full items-center gap-2 px-3 py-2 text-start text-[14px] text-red-700 hover:bg-red-50"><TrashIcon width={16} height={16} />{t("delete")}</button>
        </div>
      )}
    </li>
  );
}

export default function HistoryList({ t, conversations, activeId, onSelect, onNew, onRename, onDelete, disabled, onClose }) {
  const now = new Date();
  const sorted = [...conversations].sort((a, b) => (parseDate(b.updated_at)?.getTime() || 0) - (parseDate(a.updated_at)?.getTime() || 0));
  const groups = [["today", t("today")], ["yesterday", t("yesterday")], ["last7", t("last7")], ["older", t("older")]]
    .map(([key, label]) => [label, sorted.filter((item) => groupOf(parseDate(item.updated_at), now) === key)])
    .filter(([, items]) => items.length);
  return (
    <aside aria-label={t("historyLabel")} className="flex h-full min-h-0 w-full flex-col bg-white">
      <div className="flex items-center gap-2 p-3">
        <button type="button" onClick={onNew} disabled={disabled}
          className="flex h-11 flex-1 items-center justify-center gap-2 rounded-xl border border-line bg-white px-3.5 text-[15px] font-bold text-ink transition-colors hover:bg-brand-tint focus:outline-none focus:ring-2 focus:ring-brand-600 disabled:opacity-50"><PlusIcon />{t("newChatLabel")}</button>
        {onClose && <button type="button" onClick={onClose} aria-label={t("closeHistory")} className="grid h-11 w-11 place-items-center rounded-xl text-ink-soft hover:bg-surface lg:hidden"><CloseIcon /></button>}
      </div>
      <nav className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {!sorted.length && <p className="px-3 pt-2 text-[14px] text-ink-soft">{t("noChats")}</p>}
        {groups.map(([label, items]) => (
          <section key={label} className="mt-4 first:mt-1">
            <h3 className="mb-1 px-3 text-[12px] font-bold uppercase tracking-[0.8px] text-ink-soft">{label}</h3>
            <ul className="space-y-0.5">{items.map((item) => <Row key={item.id} t={t} item={item} active={String(item.id) === String(activeId)} busy={disabled} onSelect={onSelect} onRename={onRename} onDelete={onDelete} />)}</ul>
          </section>
        ))}
      </nav>
    </aside>
  );
}
