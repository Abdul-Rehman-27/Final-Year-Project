import api from "./api.js";

function wrap(err) {
  const code = err?.response?.data?.detail || (err?.request ? "NETWORK" : "GENERIC");
  throw Object.assign(new Error(String(code)), { code: String(code), status: err?.response?.status });
}
const get = (url, params) => api.get(url, { params }).then((r) => r.data).catch(wrap);
const post = (url, body, params) => api.post(url, body, { params }).then((r) => r.data).catch(wrap);

/** Live API only (/api/v1/reception). Every method rejects with an Error that has `.code` (e.g. ALREADY_CHECKED_IN). */
export const receptionService = {
  getProfile: () => get("/reception/profile"),
  getHospitalInfo: () => get("/reception/hospital-info"),
  getDashboard: () => get("/reception/dashboard"),
  getScans: (limit = 10) => get("/reception/scans", { limit }),
  /** code = scanned QR text, or a typed token / booking number. method = "qr" | "manual". */
  scan: (code, method = "manual") => post("/reception/check-in/scan", { code, method }),
  /** Check-in button on a list row. method "desk" (default) or "manual" (a candidate picked after an ambiguous scan). */
  checkIn: (id, method = "desk") => post(`/reception/appointments/${id}/check-in`, null, { method }),
  getToken: (id) => get(`/reception/appointments/${id}/token`),
  /** Phone scanner pairing. openPhone -> { id, secret }; pollPhone -> { phone_online, codes: [{ seq, code }], last_seq }. */
  openPhone: () => post("/reception/phone-scanner/session"),
  pollPhone: (id, after = 0) => get(`/reception/phone-scanner/session/${id}`, { after }),
  launchPhone: (id) => post(`/reception/phone-scanner/session/${id}/launch`),
  closePhone: (id) => api.delete(`/reception/phone-scanner/session/${id}`).then((r) => r.data).catch(wrap),
};

/** Public calls made by the phone page itself (no login; the pairing secret is the credential). */
export const phoneScannerService = {
  status: (secret) => get(`/phone-scanner/${encodeURIComponent(secret)}`),
  send: (secret, code) => post(`/phone-scanner/${encodeURIComponent(secret)}/codes`, { code }),
};

/** Translated message for a failed call. */
export function receptionErrorText(t, err) {
  if (!err?.response && !err?.status) return t("auth.errors.network");
  const key = `reception.errors.${err?.code}`;
  const text = t(key);
  return text === key ? t("reception.errors.GENERIC") : text;
}
