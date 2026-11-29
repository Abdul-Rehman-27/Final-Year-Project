// Pure rules for Phase 4 (kept free of React so `node --test` can check them).
export const REASON_MIN = 5;
export const SLOW_AFTER_MS = 20000;

/** Delete needs a reason of at least 5 characters after trimming (the server enforces the same rule). */
export const reasonValid = (reason) => typeof reason === "string" && reason.trim().length >= REASON_MIN;

const blank = (v) => v == null || (typeof v === "string" && !v.trim());
const hasText = (card) => !blank(card.findings) || !blank(card.impression) || !blank(card.comments)
  || (Array.isArray(card.results) && card.results.some((r) => r && Object.values(r).some((v) => !blank(v))));

/** The three lab rules: "text" (show it), "imageOnly" (fixed line + View button), "nothing" (nothing to show yet). */
export function reportCardRule(card) {
  if (hasText(card)) return "text";
  if ((card.files || []).length > 0) return "imageOnly";
  return "nothing";
}

/** Summary area state. error codes come from the portal: SUMMARY_TIMEOUT (504) vs anything else (503 etc.). */
export function summaryPhase({ loading, elapsedMs = 0, error = null }) {
  if (error) return error.code === "SUMMARY_TIMEOUT" ? "timeout" : "unavailable";
  if (loading) return elapsedMs >= SLOW_AFTER_MS ? "slow" : "preparing";
  return "ready";
}

/** Allergies card: rows, "no known allergies" (with who confirmed it) or "not recorded". */
export function allergyCardState(data) {
  if (data?.items?.length) return "rows";
  if (data?.no_known_allergies) return "none";
  return "notRecorded";
}

/** One history entry -> { key, values } for the i18n line, e.g. "Edited by Dr Y on date: severity moderate to severe". */
export function historyLine(entry) {
  const base = { who: entry.changed_by_name, id: entry.changed_by_doctor_id };
  if (entry.action === "created") return { key: "created", values: { ...base, what: entry.details?.substance || "" } };
  if (entry.action === "edited") {
    const changes = (entry.changes || []).map((c) => `${c.field}: ${c.from || "—"} → ${c.to || "—"}`).join(", ");
    return { key: "edited", values: { ...base, changes } };
  }
  if (entry.action === "deleted") return { key: "deleted", values: { ...base, what: entry.details?.substance || "", reason: entry.reason || "" } };
  return { key: entry.action, values: base };      // no_known_allergies_set / no_known_allergies_cleared
}
