import { useEffect, useRef, useState } from "react";
import { fetchHospitalContact } from "../lib/api";
import useChat from "../hooks/useChat";
import Composer from "./Composer";
import ConnectedPill from "./ConnectedPill";
import EmbeddedMessage, { AssistantAvatar } from "./EmbeddedMessage";
import HistoryList from "./HistoryList";
import { PanelIcon, PlusIcon } from "./Icons";
import ReplyChip from "./ReplyChip";

// What the CityHospital portal shows inside the iframe, ChatGPT-style and FULL WIDTH: the chat's own history panel is a flush, full-height strip
// and the chat fills the rest of the screen (no outer card, no side gutters). The portal's own sidebar is not part of this page and is never touched.
// NEW (layout only): the portal draws its menu button (small screens) and notification bell over the top corners of this frame,
// so the header below keeps free space at both ends (`ps-[64px]` / `pe-[64px]`, `lg:pe-[84px]`).
const SUGGESTIONS = [["sBookTitle", "sBookSub", "sBookText"], ["sSymTitle", "sSymSub", "sSymText"], ["sDocTitle", "sDocSub", "sDocText"], ["sHospTitle", "sHospSub", "sHospText"]];
const COLUMN = "mx-auto w-full max-w-[880px]";
const WIDE = "(min-width: 1024px)";

export default function EmbeddedChat({ patientId, t, modelStatus, title, subtitle }) {
  const chat = useChat({ patientId, stoppedText: t("stopped"), slowText: t("errorSlow") });
  const { messages, waiting, draft, setDraft, replyTo, setReplyTo, send, stop, error, failedText } = chat;
  const [contact, setContact] = useState(null);
  const [drawer, setDrawer] = useState(false);       // history drawer on narrow screens
  const [historyOpen, setHistoryOpen] = useState(true);   // NEW: on wide screens the history panel can be hidden so the chat uses the whole width
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
  const bottomRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => { fetchHospitalContact().then(setContact); }, []);
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, waiting]);
  useEffect(() => {
    const query = window.matchMedia(WIDE);
    const update = () => { setWide(query.matches); if (query.matches) setDrawer(false); };
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  const lastIndex = messages.length - 1;
  const empty = !messages.length && !waiting;
  const closeAnd = (fn) => (...args) => { setDrawer(false); return fn(...args); };
  const toggleHistory = () => { if (wide) setHistoryOpen((open) => !open); else setDrawer(true); };
  const historyShown = wide ? historyOpen : drawer;
  const iconButton = "grid h-10 w-10 shrink-0 sm:h-11 sm:w-11 place-items-center rounded-xl border border-line bg-white text-ink transition-colors hover:bg-brand-50 focus:outline-none focus:ring-2 focus:ring-brand-600 disabled:opacity-50";

  return (
    <div dir="ltr" className="relative flex h-screen overflow-hidden bg-surface font-portal text-ink">
      {drawer && <button type="button" aria-label={t("closeHistory")} onClick={() => setDrawer(false)} className="absolute inset-0 z-30 bg-ink/30 lg:hidden" />}
      <div className={`absolute inset-y-0 start-0 z-40 w-[288px] max-w-[86%] border-e border-line bg-white transition-transform lg:static lg:z-auto lg:max-w-none lg:shrink-0 lg:translate-x-0 ${historyOpen ? "" : "lg:hidden"} ${drawer ? "translate-x-0" : "-translate-x-full"}`}>
        <HistoryList t={t} conversations={chat.conversations} activeId={chat.conversationId} onSelect={closeAnd(chat.openConversation)} onNew={closeAnd(chat.newChat)}
          onRename={chat.renameConversation} onDelete={chat.deleteConversation} disabled={waiting} onClose={() => setDrawer(false)} />
      </div>

      <section aria-label={t("chatLabel")} className="flex min-w-0 flex-1 flex-col bg-surface">
        <header className="flex shrink-0 items-center gap-2 py-3 pe-[60px] ps-[60px] sm:gap-3 sm:pe-[64px] sm:ps-[64px] lg:ps-6 lg:pe-[84px]">
          <button type="button" onClick={toggleHistory} aria-label={t(historyShown ? "closeHistory" : "openHistory")} aria-expanded={historyShown} className={iconButton}><PanelIcon width={20} height={20} /></button>
          <button type="button" onClick={chat.newChat} disabled={waiting} aria-label={t("newChatLabel")} className={`${iconButton} max-[400px]:hidden ${historyOpen ? "lg:hidden" : ""}`}><PlusIcon width={20} height={20} /></button>
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-[16px] font-black leading-tight text-ink min-[400px]:text-[18px] sm:text-[24px]">{title}</h1>
            <p className="hidden truncate text-[14px] text-ink-soft sm:block">{subtitle}</p>
          </div>
          <ConnectedPill t={t} status={modelStatus} />
        </header>

        {empty ? (
          <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
            <div className={`${COLUMN} flex min-h-full flex-col justify-center px-4 pb-16 pt-4`}>
              <h2 className="text-center text-[28px] font-black leading-tight text-ink sm:text-[34px]">{t("emptyTitle")}</h2>
              <p className="mx-auto mt-2 max-w-md text-center text-[16px] leading-6 text-ink-soft">{t("emptyBody")}</p>
              <div className="mt-7">
                <Composer t={t} draft={draft} setDraft={setDraft} waiting={waiting} onSend={send} onStop={stop} inputRef={inputRef} flush large showDisclaimer={false} />
              </div>
              <div className="mt-5 flex flex-wrap justify-center gap-3">
                {SUGGESTIONS.map(([title, sub, text]) => (
                  <button key={title} type="button" title={t(sub)} onClick={() => send(t(text))} className="min-h-[44px] rounded-xl border-[1.5px] border-dashed border-brand-700 bg-white px-4 py-2.5 text-[15px] font-bold text-brand-700 transition-colors hover:bg-brand-50 focus:outline-none focus:ring-2 focus:ring-brand-600">{t(title)}</button>
                ))}
              </div>
              <p className="mt-5 text-center text-[12px] text-ink-soft">{t("disclaimer")}</p>
            </div>
          </div>
        ) : (
          <>
            <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
              <div className={`${COLUMN} flex flex-col gap-6 px-4 py-4`}>
                {messages.map((message, index) => (
                  <EmbeddedMessage key={`${index}-${message.role}`} t={t} message={message} contact={contact} onBook={send} busy={waiting}
                    canReply={index === lastIndex && message.role === "assistant" && !waiting}
                    replyActive={Boolean(replyTo) && index === lastIndex}
                    onReplyPick={(text) => { setReplyTo({ text }); inputRef.current?.focus(); }} />
                ))}
                {waiting && (
                  <div className="flex items-center gap-3" role="status">
                    <AssistantAvatar />
                    <span className="flex items-center gap-1.5 rounded-3xl border border-line bg-white px-5 py-4" aria-label={t("thinking")}>
                      {[0, 150, 300].map((delay) => <span key={delay} className="h-2 w-2 animate-bounce rounded-full bg-brand-600" style={{ animationDelay: `${delay}ms` }} />)}
                    </span>
                  </div>
                )}
                <div ref={bottomRef} />
              </div>
            </div>

            {error && (
              <div role="alert" className={`${COLUMN} flex flex-wrap items-center gap-3 px-4 pb-1 text-[14px] text-red-700`}>
                <span>{error}</span>
                {failedText && !waiting && <button type="button" onClick={() => send(failedText)} className="rounded-lg border border-red-300 bg-red-50 px-3 py-1 text-[13px] font-bold text-red-700 hover:bg-red-100 focus:outline-none focus:ring-2 focus:ring-red-400">{t("retry")}</button>}
              </div>
            )}
            {replyTo && <div className={`${COLUMN} px-4`}><ReplyChip t={t} text={replyTo.text} onClear={() => setReplyTo(null)} /></div>}
            <Composer t={t} draft={draft} setDraft={setDraft} waiting={waiting} onSend={send} onStop={stop} inputRef={inputRef} />
          </>
        )}
      </section>
    </div>
  );
}
