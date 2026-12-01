/**
 * Turns the plain-text history summary (one of four formats made by the backend) into labelled rows for the redesigned
 * "Full history summary" card. Pure functions, no React. Anything that cannot be understood falls back to one text row,
 * so the doctor never loses information.
 *
 * Row: { key, label, labelKey, kind: "chips"|"text"|"lines"|"problem"|"event"|"missing", items: [...] }
 *  - labelKey is an i18n key under doctor.overview.rows; label is raw text used when there is no key.
 */

const BULLET = /^\s*(?:[-•*–]|\d+[.)])\s+/;
const NOT_DOC = /^\s*not documented\.?\s*$/i;

const SECTION_KEYS = {
  "current diagnoses": "diagnoses",
  "active diagnoses": "diagnoses",
  "past medical history": "past",
  "medications": "medications",
  "current medications": "medications",
  "medication": "medications",
  "allergies": "allergies",
  "recent results": "results",
  "recent visits": "visits",
  "recent encounters": "visits",
  "other relevant history": "other",
  "undated": "undated",
};

const SECTION_KIND = { diagnoses: "chips", medications: "meds", allergies: "allergy", past: "lines", results: "lines", visits: "lines", other: "lines", undated: "lines" };

const clean = (s) => String(s || "").replace(/\*\*/g, "").replace(/\s+/g, " ").trim();
const stripBullet = (s) => clean(s.replace(BULLET, ""));

function headingKey(line) {
  const t = clean(line).replace(/:$/, "").toLowerCase();
  return SECTION_KEYS[t] || null;
}

function splitName(text) {
  // "Metformin 500 mg - twice daily"  ->  name + detail
  const m = text.match(/^(.+?)(?:\s+[-–—]\s+|\s*:\s+|\s+\()(.+?)\)?$/);
  return m ? { name: clean(m[1]), detail: clean(m[2]) } : { name: text, detail: "" };
}

function sectionsRows(lines) {
  const rows = []; const missing = [];
  let cur = null;
  const flush = () => {
    if (!cur) return;
    const items = cur.items.filter((i) => i && !NOT_DOC.test(i));
    if (!items.length) { if (cur.key) missing.push({ key: cur.key, labelKey: `rows.${cur.key}`, label: cur.label }); }
    else rows.push({ key: cur.key || cur.label || "text", labelKey: cur.key ? `rows.${cur.key}` : null, label: cur.label, kind: SECTION_KIND[cur.key] || "lines", items });
    cur = null;
  };
  for (const line of lines) {
    if (!BULLET.test(line)) {
      const colon = line.indexOf(":");
      const head = colon >= 0 ? line.slice(0, colon) : line;
      const hk = headingKey(head);
      if (hk) {
        flush();
        cur = { key: hk, label: clean(head), items: [] };
        const inline = colon >= 0 ? stripBullet(line.slice(colon + 1)) : "";
        if (inline) cur.items.push(inline);
        continue;
      }
    }
    if (!cur) cur = { key: null, label: "", items: [] };
    cur.items.push(stripBullet(line));
  }
  flush();
  return { rows, missing };
}

const SECTION_KEYS_LABEL = { diagnoses: "rows.diagnoses", past: "rows.past", medications: "rows.medications", allergies: "rows.allergies", results: "rows.results", visits: "rows.visits", other: "rows.other", undated: "rows.undated" };

function problemRows(lines) {
  const rows = [];
  for (const raw of lines) {
    const text = stripBullet(raw);
    if (/^other relevant history/i.test(text)) {
      const rest = clean(text.replace(/^other relevant history\s*[-–—:]?\s*/i, ""));
      if (rest && !NOT_DOC.test(rest)) rows.push({ key: "other", labelKey: "rows.other", kind: "lines", items: [rest] });
      continue;
    }
    const parts = text.split(/\s+[-–—]\s+/).map(clean).filter(Boolean);
    if (parts.length >= 2) rows.push({ key: `p${rows.length}`, kind: "problem", label: parts[0], items: [{ treatment: parts.slice(1, parts.length > 2 ? -1 : undefined).join(" – "), status: parts.length > 2 ? parts[parts.length - 1] : "" }] });
    else if (text) rows.push({ key: `p${rows.length}`, kind: "problem", label: text, items: [{ treatment: "", status: "" }] });
  }
  return rows;
}

const DATE = /^(\d{4}-\d{2}-\d{2})\s*[-–—:]?\s*(.*)$/;

function timelineRows(lines) {
  const rows = []; const undated = [];
  let inUndated = false;
  for (const raw of lines) {
    const text = stripBullet(raw);
    if (/^undated:?$/i.test(text)) { inUndated = true; continue; }
    const m = text.match(DATE);
    if (m && !inUndated) rows.push({ key: `d${rows.length}`, kind: "event", date: m[1], items: [m[2] || ""] });
    else undated.push(text.replace(/^undated\s*[-–—:]\s*/i, ""));
  }
  if (undated.length) rows.push({ key: "undated", labelKey: "rows.undated", kind: "lines", items: undated.filter((u) => !NOT_DOC.test(u)) });
  return rows.filter((r) => r.items.length);
}

function narrativeRows(text) {
  const paras = text.split(/\n\s*\n/).map(clean).filter(Boolean);
  return [{ key: "narrative", labelKey: "rows.narrative", kind: "text", items: paras.length ? paras : [clean(text)] }];
}

export function parseSummary(text, format) {
  const body = String(text || "").trim();
  if (!body) return { rows: [], missing: [] };
  const lines = body.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  let result;
  try {
    if (format === "sections") result = sectionsRows(lines);
    else if (format === "problem_based") result = { rows: problemRows(lines), missing: [] };
    else if (format === "timeline") result = { rows: timelineRows(lines), missing: [] };
    else result = { rows: narrativeRows(body), missing: [] };
  } catch { result = { rows: [], missing: [] }; }
  if (!result.rows.length && !result.missing.length) result = { rows: [{ key: "text", labelKey: "rows.summary", kind: "text", items: [body] }], missing: [] };
  return result;
}

export { splitName };
