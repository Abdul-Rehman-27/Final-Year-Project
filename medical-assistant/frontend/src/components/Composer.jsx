import { useEffect, useRef } from "react";
import { SendIcon, StopIcon } from "./Icons";

// ChatGPT-style input: one rounded box that grows with the text, round send button (square stop button while a reply is coming).
export default function Composer({ t, draft, setDraft, waiting, onSend, onStop, inputRef, flush = false, large = false, showDisclaimer = true }) {
  const local = useRef(null);
  const ref = inputRef || local;
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft, ref]);
  const canSend = Boolean(draft.trim()) && !waiting;
  return (
    <form onSubmit={(event) => { event.preventDefault(); if (canSend) onSend(draft); }} className={flush ? "w-full" : "mx-auto w-full max-w-[880px] px-4 pb-3 pt-2"}>
      <div className={`flex items-end gap-2 rounded-[28px] border border-field bg-white pe-2 ps-5 ${large ? "py-3" : "py-2"} shadow-sm transition-shadow focus-within:border-brand-600 focus-within:shadow-md focus-within:ring-2 focus-within:ring-brand-100`}>
        <textarea ref={ref} value={draft} rows={1} maxLength={12000} dir="auto" placeholder={t("placeholder")} aria-label={t("placeholder")}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (canSend) onSend(draft); } }}
          className="max-h-[200px] min-h-[40px] flex-1 resize-none bg-transparent py-2 text-[16px] leading-6 text-ink outline-none placeholder:text-ink-soft/70" />
        {waiting
          ? <button type="button" onClick={onStop} aria-label={t("stopLabel")} className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-ink text-white transition-colors hover:bg-ink/80 focus:outline-none focus:ring-2 focus:ring-brand-600 focus:ring-offset-2"><StopIcon /></button>
          : <button type="submit" disabled={!canSend} aria-label={t("sendLabel")} className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-brand-700 text-white transition-colors hover:bg-brand-800 focus:outline-none focus:ring-2 focus:ring-brand-600 focus:ring-offset-2 disabled:bg-field disabled:text-white/80"><SendIcon /></button>}
      </div>
      {showDisclaimer && <p className="mt-2 text-center text-[12px] text-ink-soft">{t("disclaimer")}</p>}
    </form>
  );
}
