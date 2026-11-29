import test from "node:test";
import assert from "node:assert/strict";
import { reasonValid, reportCardRule, summaryPhase, allergyCardState, historyLine, SLOW_AFTER_MS } from "../src/utils/allergyRules.js";

test("reason needs 5 characters after trimming", () => {
  for (const bad of [undefined, null, "", "    ", "abcd", " abcd  ", 12345]) assert.equal(reasonValid(bad), false);
  for (const ok of ["abcde", "  abcde  ", "entered by mistake"]) assert.equal(reasonValid(ok), true);
});

test("three lab rules", () => {
  assert.equal(reportCardRule({ findings: "Clear", files: [{ id: 1 }] }), "text");
  assert.equal(reportCardRule({ results: [{ test: "Hb", result: "13" }], files: [] }), "text");
  assert.equal(reportCardRule({ findings: "  ", impression: "", results: [{}], files: [{ id: 1, kind: "image" }] }), "imageOnly");
  assert.equal(reportCardRule({ findings: "", results: [], files: [] }), "nothing");
});

test("summary area states: preparing, taking longer, timeout, unavailable, ready", () => {
  assert.equal(summaryPhase({ loading: true, elapsedMs: 0 }), "preparing");
  assert.equal(summaryPhase({ loading: true, elapsedMs: SLOW_AFTER_MS - 1 }), "preparing");
  assert.equal(summaryPhase({ loading: true, elapsedMs: SLOW_AFTER_MS }), "slow");
  assert.equal(summaryPhase({ loading: false, error: { code: "SUMMARY_TIMEOUT" } }), "timeout");
  assert.equal(summaryPhase({ loading: false, error: { code: "SUMMARY_UNAVAILABLE" } }), "unavailable");
  assert.equal(summaryPhase({ loading: false, error: { code: "NETWORK" } }), "unavailable");
  assert.equal(summaryPhase({ loading: false }), "ready");
});

test("allergy card state never says 'no allergies' unless a doctor confirmed it", () => {
  assert.equal(allergyCardState({ items: [{ id: 1 }], no_known_allergies: false }), "rows");
  assert.equal(allergyCardState({ items: [], no_known_allergies: true }), "none");
  assert.equal(allergyCardState({ items: [], no_known_allergies: false }), "notRecorded");
  assert.equal(allergyCardState(null), "notRecorded");
});

test("history lines carry who, what changed and the delete reason", () => {
  const edited = historyLine({ action: "edited", changed_by_name: "Dr Y", changed_by_doctor_id: 5, changes: [{ field: "severity", from: "mild", to: "severe" }] });
  assert.equal(edited.key, "edited"); assert.match(edited.values.changes, /severity: mild → severe/); assert.equal(edited.values.who, "Dr Y");
  const del = historyLine({ action: "deleted", changed_by_name: "Dr Z", reason: "wrong patient", details: { substance: "Latex" } });
  assert.equal(del.values.reason, "wrong patient"); assert.equal(del.values.what, "Latex");
  assert.equal(historyLine({ action: "no_known_allergies_set", changed_by_name: "Dr X" }).key, "no_known_allergies_set");
});
