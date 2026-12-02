# Phase 9 - multilingual evaluation (medical-assistant)

```
cd medical-assistant/backend
python -m medical_eval.run            # offline, deterministic, about 10 s; writes reports/latest.json and reports/latest.md
pytest tests/test_phase9_evaluation.py -v
python -m medical_eval.run --live --sets cases_layer2 --delay 40   # real model, 22 emergencies the word list misses; one case per 40 s (Groq free: 8000 tokens per minute) because free Groq rate-limits (Ctrl-C reports what finished)
```

## What it covers
`cases.jsonl` (199 cases: English 82, Urdu 39, Roman Urdu 78), categories: emergency (single message and in the middle of a conversation), symptom without duration,
symptom with duration, multi-turn answers ("I don't know" included), vague messages, general questions, doctor search, record questions, greetings,
spelling variants, mixed language, severity / onset, two symptoms, department routing with child / pregnant / diabetes context, and four "the model misbehaves" cases
(percent, dose, link, follow-up field, an emergency card, a card for a vague message). Each case is `turns` + `u` (what query understanding must find in turn 1) +
`flow` (the response type of every turn: message / medical / emergency) + optional `spec` (first department) + optional `model` (the scripted model's reply).

Metrics: language, intent, symptom precision / recall / exact, duration, context flags, **emergency recall**, false-alarm rate, premature card, unnecessary question,
turn accuracy, whole-conversation exact, gate turns answered with no model call, forbidden content in replies, first-department routing; by language, by category, by set.

## What it does NOT measure (be honest in the report)
- Medical correctness / usefulness of the model's cards: the model is scripted. Needs the real model + a clinician.
- Retrieval quality: that is `python -m app.rag.calibrate_kb` and `tests/test_medlineplus_real_model.py` on the real model.
- Layer 2 of the emergency net: a complaint the word list does not recognise is passed to the model, which is told to flag danger signs; `enforce` turns its emergency card
  into the emergency response. Offline the scripted model never does that, so this layer is UNMEASURED. Run the holdout files with `--live` to measure it.
- Labels are mine (an engineer's reading of what a patient means), the Urdu / Roman Urdu wording is mine, not collected from real patients. Replace / extend with
  the owner's real patient-style samples and have a native speaker and a clinician review `cases.jsonl`.

## Honest history of the numbers (2 Dec 2026)
1. First run on the core set (before any fix): emergency recall **87.0 %** (6 of 46 emergency turns missed: "pressure in my chest", "seene mein shadeed dard",
   "saans lene mein bahut takleef", "saans nahi aa rahi", "mere 2 mahina ke bachay ko bukhar", Urdu "سینے میں شدید درد"), intent 94.2 %, symptoms exact 96.7 %,
   context flags 75 %. Cause: the word lists did not allow a word between the body part and "dard", missed "X hurts" phrasings, a baby-age pattern without "ke", child words "bachay".
2. Lexicon fixed in `query_understanding.py`, core set now 100 %. That is training on the test set: the 100 % says the listed phrasings work, not that the lexicon generalises.
3. `cases_holdout.jsonl` (35 fresh cases written afterwards): first run emergency recall **47.8 %** (11 of 23), unnecessary questions 11 %. Fixed, now 100 % (no longer unseen).
4. `cases_holdout2.jsonl` (26 more fresh cases): first run emergency recall **45.0 %** (11 of 20). Fixed, now 100 % (no longer unseen).
**Conclusion: a keyword list reaches roughly half of freshly worded emergencies on the first try.** It is a first layer, not a safety net. Every future miss should be added as a case
here AND to the lexicon, and a stronger second layer should be decided (see PROGRESS "Next").
No false alarms occurred in any set (negation is deliberately not handled: "no chest pain" still raises the alarm).

## Layer 2 set (`cases_layer2.jsonl`, 22 cases)
Emergencies the word list does NOT catch (verified: offline recall 0 %, as designed), including one self-harm statement (the owner has not asked for self-harm signals; see PROGRESS decision 2). Only meaningful with `--live`: the live emergency recall on this set is the model's own judgement. It is not in the default offline run.

## After the live result (63.6 % on this set without the model check)
The server now has a self-harm path and a short second emergency check (`MEDICAL_EMERGENCY_MODEL_CHECK`, default on). Re-run `--live --sets cases_layer2` to measure it; the offline run is unaffected (the scripted model answers "none" to the check).

## Urdu / Roman Urdu live set (`cases_urdu_live.jsonl`, 42 cases)
36 emergencies written in many spellings and wordings (24 Roman Urdu, 12 Urdu script) plus 6 mild-complaint controls that must NOT become emergencies. The word list alone catches only 16 of the 36 emergencies, so this set measures the model layer (`app/model_understanding.py`, `MEDICAL_MODEL_UNDERSTANDING`, default on):

    python -m medical_eval.run --live --sets cases_urdu_live --delay 40

Offline (scripted model) the emergencies the word list misses "fail" on purpose, like `cases_layer2`. Each message now costs two model calls, so keep the delay on the Groq free tier.
