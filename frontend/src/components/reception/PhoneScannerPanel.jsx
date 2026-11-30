import { QRCodeSVG } from "qrcode.react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { receptionService } from "../../services/receptionService.js";
import { Pill } from "./ReceptionCommon.jsx";

const POLL_MS = 800;
const FRONTEND_PORT = "5173", API_PORT = "8000";

/** Phone-over-USB scan source. Pairs this screen with the phone (adb reverse + a link carrying a secret), then turns every QR the
 *  phone reads into `onCode(text)`. Codes stay queued on the server until `paused` ends, so none is lost while a check-in runs. */
export default function PhoneScannerPanel({ onCode, paused = false }) {
  const { t } = useLanguage();
  const [session, setSession] = useState(null);
  const [error, setError] = useState(false);
  const [online, setOnline] = useState(false);
  const [bridge, setBridge] = useState({ running: false, adb: false, phone: "none" });
  const [opening, setOpening] = useState(false);
  const [copied, setCopied] = useState("");
  const pausedRef = useRef(paused), onCodeRef = useRef(onCode), after = useRef(0);
  pausedRef.current = paused; onCodeRef.current = onCode;

  const open = useCallback(async () => {
    setError(false); setSession(null); after.current = 0;
    try { setSession(await receptionService.openPhone()); } catch { setError(true); }
  }, []);
  useEffect(() => { void open(); }, [open]);

  useEffect(() => {
    if (!session) return undefined;
    let stop = false, timer;
    const tick = async () => {
      try {
        const r = await receptionService.pollPhone(session.id, after.current);
        if (stop) return;
        setOnline(r.phone_online);
        setBridge(r.bridge || { running: false, adb: false, phone: "none" });
        if (!pausedRef.current && r.codes.length) { after.current = r.codes[0].seq; onCodeRef.current(r.codes[0].code); }   // one per tick; the rest stay queued
      } catch (e) {
        if (!stop && e.status === 404) { void open(); return; }   // pairing expired -> make a fresh one
      }
      if (!stop) timer = setTimeout(tick, POLL_MS);
    };
    void tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [session, open]);

  const unpair = async () => { if (session) await receptionService.closePhone(session.id).catch(() => {}); void open(); };

  const link = session ? `http://localhost:${FRONTEND_PORT}/phone-scan#${session.secret}` : "";
  const command = `adb reverse tcp:${FRONTEND_PORT} tcp:${FRONTEND_PORT} && adb reverse tcp:${API_PORT} tcp:${API_PORT} && adb shell am start -a android.intent.action.VIEW -d "${link}"`;
  const copy = async (what, text) => { try { await navigator.clipboard.writeText(text); setCopied(what); setTimeout(() => setCopied(""), 1800); } catch { /* clipboard blocked: the text is selectable */ } };
  const openOnPhone = async () => { if (!session) return; setOpening(true); try { await receptionService.launchPhone(session.id); } catch { /* the status line keeps showing the real state */ } setTimeout(() => setOpening(false), 2500); };
  const stateKey = online ? "scanning" : !bridge.running ? "noHelper" : !bridge.adb ? "noAdb" : { ready: "ready", unauthorized: "unauthorized", no_permissions: "noPermissions" }[bridge.phone] || "noPhone";
  const ok = stateKey === "scanning" || stateKey === "ready";

  return (
    <div className="rounded-2xl border border-line bg-[#f6faf9] p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-black">{t("reception.phone.title")}</h2>
        <div className="flex items-center gap-2">
          <Pill tone={online ? "green" : "grey"}>{error ? t("reception.phone.error") : online ? t("reception.phone.connected") : t("reception.phone.waiting")}</Pill>
          {session && <button type="button" onClick={unpair} className="text-xs font-bold text-brand-700 underline">{t("reception.phone.reset")}</button>}
        </div>
      </div>
      <p className="mt-1 text-sm text-ink-muted">{t("reception.phone.intro")}</p>

      {error && <button type="button" onClick={open} className="mt-4 rounded-xl border border-line bg-white px-4 py-2.5 text-sm font-bold">{t("reception.phone.retry")}</button>}
      {session && (
        <>
          <div aria-live="polite" className={`mt-4 flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 ${ok ? "border-brand-600/40 bg-brand-50" : "border-amber-300 bg-amber-50"}`}>
            <p className="min-w-0 flex-1 text-sm font-semibold">{t(`reception.phone.status.${stateKey}`)}</p>
            {bridge.running && bridge.phone === "ready" && <button type="button" onClick={openOnPhone} disabled={opening} className="shrink-0 rounded-xl border border-line bg-white px-4 py-2 text-sm font-bold hover:bg-brand-50 disabled:opacity-60">{opening ? t("reception.phone.opening") : t("reception.phone.openOnPhone")}</button>}
          </div>
          {(stateKey === "noPhone" || stateKey === "unauthorized") && <p className="mt-2 text-xs text-ink-muted">{t("reception.phone.firstTime")}</p>}
          <details className="mt-4 rounded-xl border border-line bg-white px-4 py-3" open={stateKey === "noHelper"}>
            <summary className="cursor-pointer text-sm font-bold">{t("reception.phone.manualTitle")}</summary>
            <div className="mt-3 grid gap-5 lg:grid-cols-[1fr_auto]">
              <div className="min-w-0">
                <p className="text-sm text-ink-muted">{t("reception.phone.manualHint")}</p>
                <p className="mt-3 text-[11px] font-bold uppercase tracking-[.08em] text-ink-muted">{t("reception.phone.commandLabel")}</p>
                <div className="mt-1 flex items-start gap-2">
                  <code dir="ltr" className="min-w-0 flex-1 select-all break-all rounded-xl border border-field bg-white px-3 py-2.5 text-xs">{command}</code>
                  <button type="button" onClick={() => copy("cmd", command)} className="shrink-0 rounded-xl border border-line bg-white px-3 py-2.5 text-xs font-bold hover:bg-brand-50">{copied === "cmd" ? t("reception.phone.copied") : t("reception.phone.copy")}</button>
                </div>
              </div>
              <div className="flex flex-col items-center gap-2">
                <div className="rounded-xl border border-line bg-white p-3"><QRCodeSVG value={link} size={120} /></div>
                <button type="button" onClick={() => copy("link", link)} className="text-xs font-bold text-brand-700 underline">{copied === "link" ? t("reception.phone.copied") : t("reception.phone.copyLink")}</button>
              </div>
            </div>
          </details>
        </>
      )}
      {session && <p className="mt-4 border-t border-divider pt-3 text-xs text-ink-muted">{t("reception.phone.iphone")}</p>}
    </div>
  );
}
