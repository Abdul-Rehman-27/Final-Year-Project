import jsQR from "jsqr";

/** Decode a QR code from a <video> frame or a loaded <img>. Returns the trimmed text or "". Downscales to `max` px wide. */
export function decodeQr(source, canvas, max = 640) {
  const sw = source.videoWidth || source.naturalWidth, sh = source.videoHeight || source.naturalHeight;
  if (!sw || !sh) return "";
  const w = Math.min(max, sw), h = Math.round((w / sw) * sh);
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(source, 0, 0, w, h);
  return jsQR(ctx.getImageData(0, 0, w, h).data, w, h, { inversionAttempts: "dontInvert" })?.data?.trim() || "";
}

/** Decode a QR code from a photo file (the phone's own camera app). Tries two sizes: big photos blur small codes when shrunk. */
export async function decodeQrFile(file, canvas) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = url; });
    return decodeQr(img, canvas, 1000) || decodeQr(img, canvas, 640);
  } finally { URL.revokeObjectURL(url); }
}
