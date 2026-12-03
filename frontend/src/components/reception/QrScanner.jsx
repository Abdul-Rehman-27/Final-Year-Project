import { useCallback, useEffect, useRef, useState } from "react";
import jsQR from "jsqr";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { fill } from "./ReceptionCommon.jsx";

const SAME_CODE_PAUSE_MS = 4000;   // ignore the same code while the patient is still holding the token up

/** Camera preview that decodes QR codes with jsQR. `onCode(text)` is called once per code; `paused` stops decoding
 *  (e.g. while a check-in request is running). The camera is optional: the parent always offers manual entry too. */
export default function QrScanner({ onCode, paused = false }) {
  const { t } = useLanguage();
  const video = useRef(null);
  const canvas = useRef(null);
  const last = useRef({ text: "", at: 0 });
  const pausedRef = useRef(paused);
  const onCodeRef = useRef(onCode);
  pausedRef.current = paused;
  onCodeRef.current = onCode;
  const [devices, setDevices] = useState([]);
  const [deviceId, setDeviceId] = useState("");
  const [status, setStatus] = useState("starting");   // starting | live | denied | missing | insecure

  // start / restart the stream when the chosen camera changes
  useEffect(() => {
    let stream = null;
    let cancelled = false;
    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) { setStatus(window.isSecureContext ? "missing" : "insecure"); return; }
      setStatus("starting");
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: deviceId ? { deviceId: { exact: deviceId } } : { facingMode: "environment" }, audio: false });
        if (cancelled) { stream.getTracks().forEach((x) => x.stop()); return; }
        if (video.current) { video.current.srcObject = stream; await video.current.play().catch(() => {}); }
        setStatus("live");
        setDevices((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput"));   // labels exist only after permission
      } catch (err) {
        if (!cancelled) setStatus(err?.name === "NotFoundError" || err?.name === "OverconstrainedError" ? "missing" : "denied");
      }
    })();
    return () => { cancelled = true; stream?.getTracks().forEach((x) => x.stop()); };
  }, [deviceId]);

  // decode ~6 frames a second
  const scanFrame = useCallback(() => {
    const v = video.current, c = canvas.current;
    if (!v || !c || pausedRef.current || v.readyState < 2 || !v.videoWidth) return;
    const w = Math.min(640, v.videoWidth), h = Math.round((w / v.videoWidth) * v.videoHeight);
    c.width = w; c.height = h;
    const ctx = c.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(v, 0, 0, w, h);
    const hit = jsQR(ctx.getImageData(0, 0, w, h).data, w, h, { inversionAttempts: "dontInvert" });
    const text = hit?.data?.trim();
    if (!text) return;
    const now = Date.now();
    if (text === last.current.text && now - last.current.at < SAME_CODE_PAUSE_MS) return;
    last.current = { text, at: now };
    onCodeRef.current(text);
  }, []);
  useEffect(() => {
    if (status !== "live") return undefined;
    const id = setInterval(scanFrame, 160);
    return () => clearInterval(id);
  }, [status, scanFrame]);

  const message = { starting: t("reception.scan.cameraStarting"), denied: t("reception.scan.cameraDenied"), missing: t("reception.scan.cameraMissing"), insecure: t("reception.scan.cameraInsecure") }[status];

  return (
    <div>
      <div className="relative aspect-[16/10] overflow-hidden rounded-2xl bg-[radial-gradient(circle_at_50%_40%,#3d6b64_0%,#1f3633_60%,#142624_100%)] shadow-inner ring-1 ring-black/5" role="img" aria-label={t("reception.scan.cameraPreview")}>
        <video ref={video} muted playsInline className={`absolute inset-0 h-full w-full object-cover ${status === "live" ? "" : "hidden"}`} />
        <canvas ref={canvas} className="hidden" />
        {[["start-6 top-6", "rounded-ss-lg border-s-[3px] border-t-[3px]"], ["end-6 top-6", "rounded-se-lg border-e-[3px] border-t-[3px]"], ["start-6 bottom-6", "rounded-es-lg border-s-[3px] border-b-[3px]"], ["end-6 bottom-6", "rounded-ee-lg border-e-[3px] border-b-[3px]"]].map(([pos, b]) => <span key={pos} aria-hidden="true" className={`absolute h-10 w-10 border-teal-200/90 drop-shadow-[0_0_6px_rgba(94,234,212,.6)] ${pos} ${b}`} />)}
        {!paused && <span aria-hidden="true" className="absolute inset-x-[18%] h-0.5 animate-scanline rounded-full bg-teal-300 shadow-[0_0_12px_3px_rgba(94,234,212,.55)]" />}
        {status !== "live" && <p className="absolute inset-0 flex items-center justify-center px-10 text-center text-sm font-semibold text-white/90">{message}</p>}
      </div>
      <div className="mt-4 flex flex-wrap items-end gap-4">
        <label className="block">
          <span className="text-[11px] font-bold uppercase tracking-[.08em] text-ink-muted">{t("reception.scan.camera")}</span>
          <select value={deviceId || devices[0]?.deviceId || ""} onChange={(e) => setDeviceId(e.target.value)} disabled={devices.length < 1} className="mt-1 block min-w-[200px] rounded-xl border border-field bg-white px-3 py-2.5 text-sm font-semibold shadow-sm outline-none transition-all hover:border-brand-600/40 focus:border-brand-700 focus:shadow-[0_0_0_4px_rgba(15,118,110,0.12)]">
            {devices.length === 0 && <option value="">—</option>}
            {devices.map((d, i) => <option key={d.deviceId} value={d.deviceId}>{d.label || fill(t("reception.scan.defaultCamera"), { n: i + 1 })}</option>)}
          </select>
        </label>
        <p className="min-w-[180px] flex-1 text-sm text-ink-muted">{t("reception.scan.cameraHint")}</p>
      </div>
    </div>
  );
}
