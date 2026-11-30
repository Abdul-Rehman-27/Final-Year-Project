import { useCallback, useEffect, useRef, useState } from "react";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { phoneScannerService } from "../../services/receptionService.js";
import { decodeQr, decodeQrFile } from "../../utils/qrDecode.js";

const SAME_CODE_PAUSE_MS = 4000;

/** Opened on the receptionist's phone (over USB: `adb reverse`, then http://localhost:5173/phone-scan#<secret>).
 *  Uses the phone's own camera to read QR codes and relays the text to the reception screen. No login on the phone. */
export default function PhoneScan() {
  const { t } = useLanguage();
  const secret = decodeURIComponent(window.location.hash.slice(1));
  const video = useRef(null);
  const canvas = useRef(null);
  const last = useRef({ text: "", at: 0 });
  const [cam, setCam] = useState("starting");           // starting | live | denied | missing | insecure
  const [link, setLink] = useState(secret ? "ok" : "nosecret");   // ok | expired | nosecret
  const [receptionOnline, setReceptionOnline] = useState(false);
  const [sent, setSent] = useState(null);               // { text, ok }
  const [count, setCount] = useState(0);

  // heartbeat: tells reception the phone is here, and tells the phone if reception is still there
  useEffect(() => {
    if (!secret) return undefined;
    let stop = false, timer;
    const beat = async () => {
      try { const r = await phoneScannerService.status(secret); if (!stop) { setLink("ok"); setReceptionOnline(r.reception_online); } }
      catch (e) { if (!stop && e.status === 404) setLink("expired"); }
      if (!stop) timer = setTimeout(beat, 4000);
    };
    void beat();
    return () => { stop = true; clearTimeout(timer); };
  }, [secret]);

  // rear camera
  useEffect(() => {
    let stream = null, cancelled = false;
    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) { setCam(window.isSecureContext ? "missing" : "insecure"); return; }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
        if (cancelled) { stream.getTracks().forEach((x) => x.stop()); return; }
        if (video.current) { video.current.srcObject = stream; await video.current.play().catch(() => {}); }
        setCam("live");
      } catch (err) { if (!cancelled) setCam(err?.name === "NotFoundError" || err?.name === "OverconstrainedError" ? "missing" : "denied"); }
    })();
    return () => { cancelled = true; stream?.getTracks().forEach((x) => x.stop()); };
  }, []);

  // keep the screen on while scanning
  useEffect(() => {
    let lock = null;
    const ask = () => navigator.wakeLock?.request("screen").then((l) => { lock = l; }).catch(() => {});
    void ask();
    const again = () => { if (document.visibilityState === "visible") void ask(); };
    document.addEventListener("visibilitychange", again);
    return () => { document.removeEventListener("visibilitychange", again); lock?.release?.().catch(() => {}); };
  }, []);

  const relay = useCallback(async (text) => {
    const now = Date.now();
    if (text === last.current.text && now - last.current.at < SAME_CODE_PAUSE_MS) return;
    last.current = { text, at: now };
    try {
      await phoneScannerService.send(secret, text);
      navigator.vibrate?.(80);
      setSent({ text, ok: true }); setCount((n) => n + 1);
    } catch (e) {
      if (e.status === 404) setLink("expired");
      setSent({ text, ok: false });
    }
  }, [secret]);

  useEffect(() => {
    if (cam !== "live" || link !== "ok") return undefined;
    const id = setInterval(() => {
      const v = video.current, c = canvas.current;
      if (!v || !c || v.readyState < 2) return;
      const text = decodeQr(v, c);
      if (text) void relay(text);
    }, 160);
    return () => clearInterval(id);
  }, [cam, link, relay]);

  const onPhoto = async (e) => {
    const file = e.target.files?.[0]; e.target.value = "";
    if (!file) return;
    const text = await decodeQrFile(file, canvas.current).catch(() => "");
    if (text) { last.current = { text: "", at: 0 }; void relay(text); } else setSent({ text: "", ok: false, none: true });
  };

  const blocked = link !== "ok";
  const banner = link === "nosecret" ? t("reception.phone.page.noLink") : link === "expired" ? t("reception.phone.page.expired") : null;
  const camMsg = { starting: t("reception.scan.cameraStarting"), denied: t("reception.phone.page.camDenied"), missing: t("reception.scan.cameraMissing"), insecure: t("reception.phone.page.camInsecure") }[cam];

  return (
    <div className="flex min-h-screen flex-col bg-[#26403c] text-white" style={{ minHeight: "100dvh" }}>
      <header className="flex items-center justify-between gap-3 px-4 pb-2 pt-4">
        <h1 className="text-lg font-black">{t("reception.phone.page.title")}</h1>
        <span className={`rounded-full px-3 py-1 text-xs font-bold ${receptionOnline && !blocked ? "bg-teal-300 text-[#10302b]" : "bg-white/15 text-white/80"}`}>
          {blocked ? t("reception.phone.page.notConnected") : receptionOnline ? t("reception.phone.page.connected") : t("reception.phone.page.waitingReception")}
        </span>
      </header>

      <div className="relative mx-4 flex-1 overflow-hidden rounded-2xl bg-black/40">
        <video ref={video} muted playsInline className={`absolute inset-0 h-full w-full object-cover ${cam === "live" ? "" : "hidden"}`} />
        <canvas ref={canvas} className="hidden" />
        {cam === "live" && !blocked && <>
          <span aria-hidden="true" className="absolute left-1/2 top-1/2 h-[62vmin] w-[62vmin] -translate-x-1/2 -translate-y-1/2 rounded-3xl border-2 border-white/80" />
          <span aria-hidden="true" className="absolute left-1/2 top-1/2 h-0.5 w-[54vmin] -translate-x-1/2 animate-pulse bg-teal-300" />
        </>}
        {(cam !== "live" || banner) && <p className="absolute inset-0 flex items-center justify-center bg-black/55 px-8 text-center text-sm font-semibold">{banner || camMsg}</p>}
      </div>

      <footer className="space-y-3 px-4 pb-5 pt-3" style={{ paddingBottom: "max(1.25rem, env(safe-area-inset-bottom))" }}>
        <p aria-live="polite" className={`min-h-[2.5rem] text-center text-sm font-bold ${sent && !sent.ok ? "text-red-300" : "text-teal-200"}`}>
          {sent?.none ? t("reception.phone.page.noQr") : sent ? (sent.ok ? `${t("reception.phone.page.sent")} · ${sent.text.slice(0, 40)}` : t("reception.phone.page.sendFailed")) : t("reception.phone.page.hint")}
        </p>
        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-white/70">{t("reception.phone.page.count").replace("{n}", count)}</span>
          <label className={`cursor-pointer rounded-xl border border-white/30 px-4 py-2.5 text-sm font-bold ${blocked ? "pointer-events-none opacity-40" : ""}`}>
            {t("reception.phone.page.takePhoto")}
            <input type="file" accept="image/*" capture="environment" className="hidden" onChange={onPhoto} disabled={blocked} />
          </label>
        </div>
      </footer>
    </div>
  );
}
