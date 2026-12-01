import test from "node:test";
import assert from "node:assert/strict";
import { parseSummary } from "../src/utils/historySummaryParse.js";

test("sections: rows, medications and Not documented go to the missing list", () => {
  const text = `Current diagnoses:\n- Diabetes\n- Cancer\nPast medical history:\n- Not documented\nMedications:\n- abc 4 units - 3x daily after eating\nAllergies:\n- Plants (mild sneezing)\nRecent results:\nNot documented\nRecent visits:\n- Completed appointment, 30 Nov 2026`;
  const { rows, missing } = parseSummary(text, "sections");
  assert.deepEqual(rows.map((r) => r.key), ["diagnoses", "medications", "allergies", "visits"]);
  assert.deepEqual(missing.map((m) => m.key), ["past", "results"]);
  assert.equal(rows[1].items[0], "abc 4 units - 3x daily after eating");
});

test("problem_based: diagnosis - treatment - status, plus other history", () => {
  const text = `1. Diabetes - Metformin 500 mg - Active\n2. Cancer - Not documented - Active\nOther relevant history: Plant allergy`;
  const { rows } = parseSummary(text, "problem_based");
  assert.equal(rows.length, 3);
  assert.equal(rows[0].label, "Diabetes");
  assert.deepEqual(rows[0].items[0], { treatment: "Metformin 500 mg", status: "Active" });
  assert.equal(rows[2].key, "other");
});

test("timeline: dated events and an Undated group", () => {
  const text = `2026-11-30 - Completed appointment\n2026-12-01 - Prescription abc issued\nUndated\n- Plant allergy`;
  const { rows } = parseSummary(text, "timeline");
  assert.equal(rows[0].date, "2026-11-30");
  assert.equal(rows[1].items[0], "Prescription abc issued");
  assert.equal(rows[2].key, "undated");
  assert.deepEqual(rows[2].items, ["Plant allergy"]);
});

test("narrative becomes one text row; empty text gives no rows; odd text falls back", () => {
  assert.equal(parseSummary("22-year-old male with diabetes.", "narrative").rows[0].kind, "text");
  assert.deepEqual(parseSummary("", "sections"), { rows: [], missing: [] });
  assert.equal(parseSummary("Just some words", "timeline").rows[0].items[0], "Just some words");
});
