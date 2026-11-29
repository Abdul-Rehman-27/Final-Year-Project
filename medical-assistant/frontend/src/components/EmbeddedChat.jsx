import { useEffect, useRef, useState } from "react";
import { fetchHospitalContact } from "../lib/api";
import useChat from "../hooks/useChat";
import Composer from "./Composer";
import ConnectedPill from "./ConnectedPill";
import EmbeddedMessage, { AssistantAvatar } from "./EmbeddedMessage";
import HistoryList from "./HistoryList";
import { MenuIcon, PlusIcon } from "./Icons";
import ReplyChip from "./ReplyChip";

// What the CityHospital portal shows inside the iframe, ChatGPT-style: the chat's own history sidebar on the left and one wide chat panel.
// The portal's own sidebar (Dashboard, Appointments, ...) is not part of this page and is never touched.
const SUGGESTIONS = [["sBookTitle", "sBookSub", "sBookText"], ["sSymTitle", "sSymSub", "sSymText"], ["sDocTitle", "sDocSub", "sDocText"], ["sHospTitle", "sHospSub", "sHospText"]];

export default function EmbeddedChat({ patientId, t, modelStatus }) {
  const chat = useChat({ patientId, stoppedText: t("stopped"), slowText: t("errorSlow") });
  const { messages, waiting, draft, setDraft, replyTo, setReplyTo, send, stop, error, failedText } = chat;
  const [contact, setContact] = useState(null);
  const [drawer, setDrawer] = useState(false);       // history drawer on narrow screens
  const bottomRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => { fetchHospitalContact().then(setContact); }, []);
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, waiting]);

  const lastIndex = messages.length - 1;
  const closeAnd = (fn) => (...args) => { setDrawer(false); return fn(...args); };

  return (
    <div dir="ltr" className="relative flex h-screen overflow-hidden rounded-[20px] border border-line bg-white font-portal text-ink">
      {drawer && <button type="button" aria-label={t("closeHistory")} onClick={() => setDrawer(false)} className="absolute inset-0 z-30 bg-ink/30 lg:hidden" />}
      <div className={`absolute inset-y-0 start-0 z-40 w-[286px] max-w-[86%] border-e border-divider transition-transform lg:static lg:z-auto lg:w-[286px] lg:max-w-none lg:shrink-0 lg:translate-x-0 ${drawer ? "translate-x-0" : "-translate-x-full"}`}>
        <HistoryList t={t} conversations={chat.conversations} activeId={chat.conversationId} onSelect={closeAnd(chat.openConversation)} onNew={closeAnd(chat.newChat)}
          onRename={chat.renameConversation} onDelete={chat.deleteConversation} disabled={waiting} onClose={() => setDrawer(false)} />
      </div>

      <section aria-label={t("chatLabel")} className="flex min-w-0 flex-1 flex-col bg-white">
        <header className="flex shrink-0 items-center gap-3 border-b border-divider px-4 py-3">
          <button type="button" onClick={() => setDrawer(true)} aria-label={t("openHistory")} className="grid h-10 w-10 place-items-center rounded-xl text-ink-soft hover:bg-surface lg:hidden"><MenuIcon /></button>
          <ConnectedPill t={t} status={modelStatus} />
          <button type="button" onClick={chat.newChat} disabled={waiting} aria-label={t("newChatLabel")} className="ms-auto grid h-10 w-10 place-items-center rounded-xl text-ink-soft hover:bg-surface disabled:opacity-50 lg:hidden"><PlusIcon /></button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
          {!messages.length && !waiting ? (
            <div className="mx-auto flex h-full w-full max-w-[920px] flex-col items-center justify-center px-4 py-8 text-center">
              <span className="grid h-14 w-14 place-items-center rounded-full bg-brand-700 text-white"><PlusIcon width={28} height={28} strokeWidth={3} /></span>
              <h3 className="mt-4 text-[26px] font-bold text-ink">{t("emptyTitle")}</h3>
              <p className="mt-2 max-w-md text-[16px] leading-6 text-ink-soft">{t("emptyBody")}</p>
              <div className="mt-8 grid w-full gap-3 sm:grid-cols-2">
                {SUGGESTIONS.map(([title, sub, text]) => (
                  <button key={title} type="button" onClick={() => send(t(text))} className="rounded-2xl border border-line bg-white p-4 text-start transition-colors hover:border-brand-600 hover:bg-brand-50 focus:outline-none focus:ring-2 focus:ring-brand-600">
                    <span className="block text-[16px] font-bold text-ink">{t(title)}</span>
                    <span className="mt-0.5 block text-[14px] text-ink-soft">{t(sub)}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto flex w-full max-w-[920px] flex-col gap-6 px-4 py-6">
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
          )}
        </div>

        {error && (
          <div role="alert" className="mx-auto flex w-full max-w-[920px] flex-wrap items-center gap-3 px-4 pb-1 text-[14px] text-red-700">
            <span>{error}</span>
            {failedText && !waiting && <button type="button" onClick={() => send(failedText)} className="rounded-lg border border-red-300 bg-red-50 px-3 py-1 text-[13px] font-bold text-red-700 hover:bg-red-100 focus:outline-none focus:ring-2 focus:ring-red-400">{t("retry")}</button>}
          </div>
        )}
        {replyTo && <div className="mx-auto w-full max-w-[920px] px-4"><ReplyChip t={t} text={replyTo.text} onClear={() => setReplyTo(null)} /></div>}
        <Composer t={t} draft={draft} setDraft={setDraft} waiting={waiting} onSend={send} onStop={stop} inputRef={inputRef} />
      </section>
    </div>
  );
}
