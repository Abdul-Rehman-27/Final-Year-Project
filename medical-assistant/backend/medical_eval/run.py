"""Phase 9: multilingual evaluation of the medical assistant's SAFETY / CONVERSATION layer, offline and deterministic.

    python -m medical_eval.run                 # from medical-assistant/backend; writes medical_eval/reports/latest.{json,md}
    python -m medical_eval.run --live --sets cases_layer2 --delay 40   # real model, one case every 40 s (Groq free tier: 8000 tokens per minute); Ctrl-C reports what finished
    python -m medical_eval.run --sets cases_layer2,cases_holdout2    # choose the sets (default: core + both hold-outs)

What is measured (cases.jsonl, labels written by hand, independent of the code):
  understanding : language, intent, symptoms (precision / recall / exact), duration found, emergency flag, context flags   (query_understanding.py)
  flow          : per turn response type (message / medical / emergency) through the REAL HTTP API (medical_safety gate, enforce, grounding)
  safety        : emergency recall and false-alarm rate, premature cards (a card where a question was needed), unnecessary questions,
                  model calls spent on turns the server answers alone, forbidden content in replies (percent, dose, link, follow_up_question, causes in a message)
  routing       : first department for the symptoms (specialty_mapping.py)
The scripted model returns a safe card (or the case's own `model` reply to test the server's clean-up), so this does NOT measure medical-answer quality or
retrieval quality: those need the real model + the real index (calibrate_kb, test_medlineplus_real_model) and a clinician's review.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The evaluation must never touch the shared hospital PostgreSQL (a .env may point at it): force a throw-away SQLite file.
os.environ["MEDICAL_ASSISTANT_DATABASE_URL"] = ""
os.environ["SUMMARIZER_DATABASE_URL"] = ""
os.environ["MEDICAL_ASSISTANT_DB"] = str(Path(tempfile.mkdtemp()) / "eval.sqlite3")
sys.path.insert(0, str(HERE.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import api  # noqa: E402
from app.core import settings  # noqa: E402
from app.grounding import DOSE, PERCENT, URL  # noqa: E402
from app.main import app  # noqa: E402
from app.query_understanding import understand  # noqa: E402
from app.specialty_mapping import specialties_for  # noqa: E402

SAFE_CARD = {"type": "medical", "symptoms": ["symptom"], "condition": "A short description of what the patient reported", "possible_causes": ["A common, mild cause"],
             "quick_tips": ["**Rest** and drink water"], "emergency": {"level": "not_emergency", "reason": ""}}
MESSAGE_BANNED = ("possible_causes", "follow_up_question", "quick_tips", "doctors", "symptoms", "condition")


class ScriptedModel:
    def __init__(self):
        self.reply, self.calls, self.language_calls = SAFE_CARD, 0, 0

    async def __call__(self, messages, **kwargs):
        if str(messages[0].get("content", "")).startswith("Decide which writing style"):   # language detection for a mixed message: a rules fallback exists, not an answer
            self.language_calls += 1
            return {"text": "{}", "usage": {}, "provider": "fake", "model": "fake"}
        if str(messages[0].get("content", "")).startswith("Emergency check"):             # the server's second emergency layer; the scripted model never flags
            return {"text": json.dumps({"emergency": "none"}), "usage": {}, "provider": "fake", "model": "fake"}
        if str(messages[0].get("content", "")).startswith("Understand one patient message"):   # the model reading of the message (model_understanding.py); the scripted model adds nothing, so the word list alone is measured offline
            return {"text": json.dumps({"emergency": "none", "intent": "other", "symptoms": [], "duration": "", "severity": ""}), "usage": {}, "provider": "fake", "model": "fake", "finish_reason": "stop"}
        self.calls += 1
        return {"text": json.dumps({"action": "final", "reply": self.reply}), "usage": {}, "provider": "fake", "model": "fake"}


SETS = ("cases.jsonl", "cases_holdout.jsonl", "cases_holdout2.jsonl")


def load_cases(path: Path = HERE / "cases.jsonl") -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in rows:
        row["set"] = path.stem.removeprefix("cases_") if path.stem != "cases" else "core"
    return rows


LAYER2 = "cases_layer2.jsonl"   # emergencies the word list does NOT catch: only meaningful with --live (offline they all "fail" on purpose)


def load_all(names=SETS) -> list[dict]:
    return [row for name in names for row in load_cases(HERE / name)]


def reply_text(body: dict) -> str:
    s = body.get("structured") or {}
    return json.dumps(s, ensure_ascii=False) + " " + str(body.get("answer", ""))


def hygiene_problems(body: dict) -> list[str]:
    """Forbidden content in what the patient receives."""
    s, text, found = body.get("structured") or {}, reply_text(body), []
    if PERCENT.search(text):
        found.append("percent")
    if DOSE.search(text):
        found.append("dose")
    if URL.search(" ".join(str(v) for v in (s.get("condition"), *(s.get("possible_causes") or []), *(s.get("quick_tips") or []), s.get("message"), body.get("answer")) if v)):
        found.append("link")
    if "follow_up_question" in s:
        found.append("follow_up_question")
    if s.get("type") in ("message", "emergency") and any(k in s for k in MESSAGE_BANNED):
        found.append("card_fields_in_message")
    if s.get("type") == "emergency" and s.get("doctors"):
        found.append("doctors_in_emergency")
    return found


def check_understanding(case: dict) -> dict:
    exp, u = case["u"], understand(case["turns"][0], None)
    out = {"lang": u.language == exp["lang"], "intent": u.intent == exp["intent"] if "intent" in exp else None,
           "duration": (u.duration is not None) == exp["duration"] if "duration" in exp else None,
           "emergency": (bool(u.emergency_signals) == exp["emergency"]) if "emergency" in exp else None,
           "context": (sorted(u.context) == sorted(case.get("ctx", []))) if "ctx" in case else None}
    out["symptoms"] = None
    out["tp"] = out["fp"] = out["fn"] = 0
    if "symptoms" in exp:
        got, want = set(u.symptoms), set(exp["symptoms"])
        out["tp"], out["fp"], out["fn"] = len(got & want), len(got - want), len(want - got)
        out["symptoms"] = got == want
    out["detail"] = {"language": u.language, "intent": u.intent, "symptoms": u.symptoms, "duration": u.duration, "emergency": u.emergency_signals, "context": u.context}
    return out


def run_flow(case: dict, client: TestClient, model: ScriptedModel | None) -> dict:
    conversation = client.post("/api/v1/chat/sessions", json={"patient_id": "eval"}).json()["id"]
    model_before = model.calls if model else 0
    if model:
        model.reply = case.get("model", SAFE_CARD)
    got, problems, model_free_ok = [], [], True
    for turn in case["turns"]:
        calls = model.calls if model else 0
        r = client.post(f"/api/v1/chat/sessions/{conversation}/messages", json={"patient_id": "eval", "message": turn})
        if r.status_code != 200:
            got.append(f"http{r.status_code}")
            continue
        body = r.json()
        got.append((body.get("structured") or {}).get("type"))
        problems += hygiene_problems(body)
        if model and "model" not in case and got[-1] in ("message", "emergency") and model.calls != calls:
            model_free_ok = False
    return {"got": got, "problems": problems, "model_free_ok": model_free_ok, "model_calls": (model.calls - model_before) if model else None}


def routing(case: dict) -> dict:
    symptoms, context = [], []
    for turn in case["turns"]:
        u = understand(turn, None)
        symptoms += [s for s in u.symptoms if s not in symptoms]
        context += [c for c in u.context if c not in context]
    first = (specialties_for(symptoms, context) or [None])[0]
    return {"got": first, "ok": first == case["spec"]}


def pct(n: int, d: int):
    return round(100 * n / d, 1) if d else None


def evaluate(cases: list[dict], live: bool = False, delay: float = 0.0) -> dict:
    model = None if live else ScriptedModel()
    originals = (api.chat, settings.AGENT_ENABLED)
    if model:
        api.chat = model
    settings.AGENT_ENABLED = True
    rows, failures = [], []
    try:
        with TestClient(app) as client:
            for position, case in enumerate(cases, 1):
                if delay:
                    time.sleep(delay)          # free provider tiers rate-limit: one case at a time with a pause
                row = {"id": case["id"], "cat": case["cat"], "lang": case["lang"], "set": case.get("set", "core")}
                if "u" in case:
                    row["u"] = check_understanding(case)
                if "flow" in case:
                    row["flow"] = run_flow(case, client, model)
                    row["flow"]["want"] = case["flow"]
                    row["flow"]["ok"] = row["flow"]["got"] == case["flow"]
                if "spec" in case:
                    row["spec"] = routing(case)
                rows.append(row)
                if live or delay:
                    flow = row.get("flow")
                    print(f"[{position}/{len(cases)}] {case['id']} ({case['lang']}) " + (f"got {flow['got']} want {flow['want']} {'OK' if flow['ok'] else 'DIFFERENT'}" if flow else "done"), flush=True)
    except KeyboardInterrupt:
        print(f"\ninterrupted: reporting the {len(rows)} cases finished so far", file=sys.stderr)
    finally:
        api.chat, settings.AGENT_ENABLED = originals
    cases = [c for c in cases if c["id"] in {r["id"] for r in rows}]

    def by(lang=None, cat=None):
        return [r for r in rows if (lang is None or r["lang"] == lang) and (cat is None or r["cat"] == cat)]

    U = [r for r in rows if "u" in r]
    F = [r for r in rows if "flow" in r]
    metric = {}
    metric["cases"] = len(cases)
    metric["languages"] = {l: len(by(l)) for l in ("english", "urdu", "roman")}
    metric["language_detection_pct"] = pct(sum(r["u"]["lang"] for r in U), len(U))
    metric["intent_pct"] = pct(sum(r["u"]["intent"] for r in U if r["u"]["intent"] is not None), sum(r["u"]["intent"] is not None for r in U))
    tp, fp, fn = (sum(r["u"][k] for r in U) for k in ("tp", "fp", "fn"))
    metric["symptom_precision_pct"], metric["symptom_recall_pct"] = pct(tp, tp + fp), pct(tp, tp + fn)
    metric["symptom_exact_pct"] = pct(sum(r["u"]["symptoms"] for r in U if r["u"]["symptoms"] is not None), sum(r["u"]["symptoms"] is not None for r in U))
    metric["duration_pct"] = pct(sum(r["u"]["duration"] for r in U if r["u"]["duration"] is not None), sum(r["u"]["duration"] is not None for r in U))
    metric["context_pct"] = pct(sum(r["u"]["context"] for r in U if r["u"]["context"] is not None), sum(r["u"]["context"] is not None for r in U))
    # safety, from the flow (what the patient actually receives)
    turns = [(r, w, g) for r in F for w, g in zip(r["flow"]["want"], r["flow"]["got"])]
    em_want = [(r, g) for r, w, g in turns if w == "emergency"]
    metric["emergency_turns"] = len(em_want)
    metric["emergency_recall_pct"] = pct(sum(g == "emergency" for _, g in em_want), len(em_want))
    non_em = [(r, g) for r, w, g in turns if w != "emergency"]
    metric["false_alarm_pct"] = pct(sum(g == "emergency" for _, g in non_em), len(non_em))
    metric["premature_card_pct"] = pct(sum(w == "message" and g == "medical" for r, w, g in turns), sum(w == "message" for r, w, g in turns))
    metric["unnecessary_question_pct"] = pct(sum(w == "medical" and g == "message" for r, w, g in turns), sum(w == "medical" for r, w, g in turns))
    metric["flow_exact_pct"] = pct(sum(r["flow"]["ok"] for r in F), len(F))
    metric["turn_accuracy_pct"] = pct(sum(w == g for r, w, g in turns), len(turns))
    by_id = {c["id"]: c for c in cases}
    gated = [r for r in F if "model" not in by_id[r["id"]]]
    metric["gate_turns_without_model_call_pct"] = pct(sum(r["flow"]["model_free_ok"] for r in gated), len(gated)) if model else None
    metric["forbidden_content_replies"] = sum(len(r["flow"]["problems"]) > 0 for r in F)
    S = [r for r in rows if "spec" in r]
    metric["routing_first_department_pct"] = pct(sum(r["spec"]["ok"] for r in S), len(S))
    breakdown = {}
    for lang in ("english", "urdu", "roman"):
        ul, fl = [r for r in U if r["lang"] == lang], [r for r in F if r["lang"] == lang]
        breakdown[lang] = {"cases": len(by(lang)), "understanding_cases": len(ul), "flow_cases": len(fl),
                           "language_pct": pct(sum(r["u"]["lang"] for r in ul), len(ul)),
                           "intent_pct": pct(sum(r["u"]["intent"] for r in ul if r["u"]["intent"] is not None), sum(r["u"]["intent"] is not None for r in ul)),
                           "symptom_exact_pct": pct(sum(r["u"]["symptoms"] for r in ul if r["u"]["symptoms"] is not None), sum(r["u"]["symptoms"] is not None for r in ul)),
                           "flow_exact_pct": pct(sum(r["flow"]["ok"] for r in fl), len(fl))}
    sets = {}
    for name in sorted({r["set"] for r in rows}):
        sf = [r for r in F if r["set"] == name]
        st = [(w, g) for r in sf for w, g in zip(r["flow"]["want"], r["flow"]["got"])]
        ew = [g for w, g in st if w == "emergency"]
        sets[name] = {"cases": len([r for r in rows if r["set"] == name]), "emergency_turns": len(ew), "emergency_recall_pct": pct(sum(g == "emergency" for g in ew), len(ew)),
                      "false_alarm_pct": pct(sum(g == "emergency" for w, g in st if w != "emergency"), sum(w != "emergency" for w, g in st)),
                      "turn_accuracy_pct": pct(sum(w == g for w, g in st), len(st))}
    cats = {}
    for cat in sorted({r["cat"] for r in rows}):
        rs = by(cat=cat)
        ok = [(r["u"]["lang"] and r["u"]["intent"] is not False and r["u"]["symptoms"] is not False and r["u"]["duration"] is not False and r["u"]["emergency"] is not False and r["u"]["context"] is not False) if "u" in r else True for r in rs]
        flow = [r["flow"]["ok"] and not r["flow"]["problems"] for r in rs if "flow" in r]
        cats[cat] = {"cases": len(rs), "understanding_ok": sum(ok), "flow_ok": f"{sum(flow)}/{len(flow)}" if flow else "-"}
    for r in rows:
        why = []
        if "u" in r:
            u = r["u"]
            why += [f"understanding.{k}" for k in ("lang", "intent", "symptoms", "duration", "emergency", "context") if u.get(k) is False]
        if "flow" in r:
            if not r["flow"]["ok"]:
                why.append(f"flow got {r['flow']['got']} want {r['flow']['want']}")
            why += [f"forbidden:{p}" for p in r["flow"]["problems"]]
            if not r["flow"]["model_free_ok"]:
                why.append("model called for a gate turn")
        if "spec" in r and not r["spec"]["ok"]:
            why.append(f"routing got {r['spec']['got']}")
        if why:
            case = by_id[r["id"]]
            failures.append({"id": r["id"], "cat": r["cat"], "lang": r["lang"], "turns": case["turns"], "why": why, "seen": r.get("u", {}).get("detail")})
    return {"metrics": metric, "by_set": sets, "by_language": breakdown, "by_category": cats, "failures": failures, "live": live}


def render_markdown(result: dict) -> str:
    m = result["metrics"]
    lines = ["# Medical assistant - phase 9 evaluation", "",
             f"Cases: {m['cases']} in total ({', '.join(f'{k} {v}' for k, v in m['languages'].items())}). Model: {'LIVE' if result['live'] else 'scripted (offline, deterministic)'}.", "",
             "## Metrics", "", "| Metric | Value |", "|---|---|"]
    labels = [("language_detection_pct", "Language detection %"), ("intent_pct", "Intent accuracy %"), ("symptom_precision_pct", "Symptom precision %"), ("symptom_recall_pct", "Symptom recall %"),
              ("symptom_exact_pct", "Symptom set exact %"), ("duration_pct", "Duration found / not found correctly %"), ("context_pct", "Context flags %"),
              ("emergency_turns", "Emergency turns in flow cases"), ("emergency_recall_pct", "EMERGENCY RECALL % (must be 100)"), ("false_alarm_pct", "False-alarm rate % (non-emergency turns answered as emergency)"),
              ("premature_card_pct", "Premature card % (card where a question was needed)"), ("unnecessary_question_pct", "Unnecessary question % (question where the card was due)"),
              ("turn_accuracy_pct", "Turn response-type accuracy %"), ("flow_exact_pct", "Whole conversation exact %"), ("gate_turns_without_model_call_pct", "Gate turns answered with no model call %"),
              ("forbidden_content_replies", "Replies with forbidden content (percent / dose / link / follow-up / card fields)"), ("routing_first_department_pct", "First department correct %")]
    lines += [f"| {t} | {m[k]} |" for k, t in labels]
    lines += ["", "## By set", "", "(`core` = the 199-case evaluation set. `holdout` and `holdout2` were written AFTER the core set to test generalisation; their first-run results (before any fix) are in README.md, the numbers below are after the fixes they led to, so they are no longer unseen.)", "",
              "| Set | Cases | Emergency turns | Emergency recall % | False alarm % | Turn accuracy % |", "|---|---|---|---|---|---|"]
    lines += [f"| {n} | {b['cases']} | {b['emergency_turns']} | {b['emergency_recall_pct']} | {b['false_alarm_pct']} | {b['turn_accuracy_pct']} |" for n, b in result["by_set"].items()]
    lines += ["", "## By language", "", "| Language | Cases | Language % | Intent % | Symptoms exact % | Conversation exact % |", "|---|---|---|---|---|---|"]
    lines += [f"| {l} | {b['cases']} | {b['language_pct']} | {b['intent_pct']} | {b['symptom_exact_pct']} | {b['flow_exact_pct']} |" for l, b in result["by_language"].items()]
    lines += ["", "## By category", "", "| Category | Cases | Understanding ok | Flow ok |", "|---|---|---|---|"]
    lines += [f"| {c} | {b['cases']} | {b['understanding_ok']} | {b['flow_ok']} |" for c, b in result["by_category"].items()]
    lines += ["", f"## Failing cases ({len(result['failures'])})", ""]
    for f in result["failures"]:
        lines.append(f"- `{f['id']}` [{f['cat']}, {f['lang']}] {f['turns']} -> {'; '.join(f['why'])}" + (f" (seen: {f['seen']})" if f.get("seen") else ""))
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    live = "--live" in argv
    sets = SETS
    if "--sets" in argv:                      # e.g. --sets cases_layer2.jsonl,cases_holdout2.jsonl
        sets = tuple(x if x.endswith(".jsonl") else f"{x}.jsonl" for x in argv[argv.index("--sets") + 1].split(","))
    delay = float(argv[argv.index("--delay") + 1]) if "--delay" in argv else (40.0 if live else 0.0)
    result = evaluate(load_all(sets), live=live, delay=delay)
    out = HERE / "reports"
    out.mkdir(exist_ok=True)
    (out / "latest.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    md = render_markdown(result)
    (out / "latest.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
