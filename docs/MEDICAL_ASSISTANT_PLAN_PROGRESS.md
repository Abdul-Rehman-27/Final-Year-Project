# Medical assistant implementation plan - progress

Plan: `CityHospital_Medical_Assistant_Implementation_Plan.pdf` (phases 0-9). Scope: `medical-assistant/` only (patient chatbot). The rest of the portal (`frontend/`, `backend/`) is NOT touched.
Last update: 2 Dec 2026 (phase 3 built and measured with the real model).

| Phase | State |
|---|---|
| 0 Baseline audit + regression test | DONE (1 Dec) |
| 1 Multilingual query understanding | DONE (2 Dec) |
| 2 Conversational clarification + state + gate | DONE (2 Dec) |
| 8 Frontend rendering (message / medical / emergency) | DONE (2 Dec) |
| 5 (part) No percentages / no follow_up_question in the medical schema | DONE (2 Dec) |
| 3 Knowledge base expansion + ingestion (MedlinePlus) | DONE and MEASURED with the real multilingual-e5-small on the owner's machine (2 Dec). Index built: 3786 chunks, 0 errors. Awaiting owner approval for phase 4 |
| 4 `search_medical_knowledge` tool in the existing agent | NOT STARTED (waiting for owner approval after the real-model check) |
| 5 (rest) Evidence grounding + citations (`grounding.py`) | NOT STARTED (needs phase 4) |
| 6 Specialty mapping (`specialty_mapping.py`) | NOT STARTED |
| 7 Lab / prescription explanations (`record_explanations.py`) | NOT STARTED |
| 9 150-200 case multilingual evaluation set + metrics | NOT STARTED (the mandatory regression cases that exist today are listed below) |

## What changed (2 Dec 2026)

### Backend (`medical-assistant/backend/app/`)
- NEW `query_understanding.py` (phase 1): rule-based, no model call. `understand(text, language)` -> language, intent (`emergency_signal`, `symptom_report`, `diagnosis_request`, `general_medical_question`, `vague_medical`, `record_explanation`, `doctor_search`, `other`), symptoms, duration, severity, onset, context flags, emergency signals. Only what the patient wrote is extracted; unknown stays `None`. Roman Urdu spelling variants are normalised for matching only.
- NEW `medical_safety.py` (phase 2): `assess_turn` (runs BEFORE the model on every message) and `enforce` (checks the model's reply).
  - Emergency signals are checked on every message first -> server-written localised `{"type":"emergency", message, emergency:{level, reason}}`; no model call, no question, no doctor cards.
  - Missing required information (`REQUIRED_FIELDS = symptoms, duration`) -> ONE plain `{"type":"message"}` question in the patient's language, no model call. Each field is asked at most once; "I don't know" counts as an answer; free-text answers are stored in the patient's own words. No fixed number of rounds.
  - State is kept in the existing `conversations.state` under `medical_context` and cleared after a medical / emergency reply.
  - `enforce`: a model reply of type `medical` with level `emergency` becomes the emergency response; a model card for a message the gate did not clear (e.g. a complaint outside the word list) is replaced by the next question.
- `api.py`: gate wired into `agent_reply` and `triage_reply` (AGENT_ENABLED=false uses the same gate); `follow_up_question` removed from the prompt and the medical schema (a legacy value from a model becomes a plain message); percentages removed from the prompt, `clean_causes` (now a list of names), `cause_text`, `structured_to_text`; `ROMAN_WORDS` extended (the supervisor example "mujhy bemari k baray ma batain" was being detected as English - this was a root cause).
- `tools.py`: `assemble_reply` leaves `type: emergency` alone.

### Frontend (`medical-assistant/frontend/src/`)
- `EmbeddedMessage.jsx`: follow-up extraction and ClarifyChip removed; `message` = plain bubble; `medical` = card; `emergency` = `EmergencyNotice`.
- NEW `components/EmergencyNotice.jsx`, NEW `lib/emergency.js` (shared call line, hospital number + 1122).
- `StructuredReply.jsx`: percent bars and follow-up rendering removed; causes are a plain list ("possibilities only, not a diagnosis"). Old saved replies with `follow_up_question` / `{name, percent}` still load and are shown without them.
- `StandaloneChat.jsx` renders the emergency type. `ClarifyChip.jsx` deleted (no other feature used it) and the `oneMoreQuestion` strings removed from `lib/i18n.js`.
- NEW `tests/render_check.mjs` (run `node tests/render_check.mjs` in `medical-assistant/frontend`): message / medical / emergency rendering checks, 8 pass.

### Tests (`medical-assistant/backend/tests/`)
- `test_phase0_vague_query_baseline.py`: xfail removed, now live (2 pass).
- NEW `test_query_understanding.py`, NEW `test_medical_safety.py` (through the real API, scripted model).
- Existing tests changed because they encoded behaviour the plan forbids (test code only):
  - `test_agent_config.py`, `test_agent_guards.py::test_flag_off_never_shows_raw_json`: "I have a mild headache" -> "... since yesterday" (a headache with no duration now gets a question, as the plan requires).
  - `test_agent_guards.py::test_symptoms_give_triage_plus_doctor_cards`: "chest pain for two days" -> "sore throat for two days" (chest pain is an emergency sign now).
  - `test_agent_guards.py::test_emergency_first_answer_runs_no_tool`: expects 0 model calls and `type == "emergency"`.
  - `test_language.py`: cause test now expects names only.

### Test results (sandbox, no chromadb / torch)
`pytest` without `test_rag_real_model.py`, `test_rag_vector.py`, `test_record_search.py`: **263 pass, 12 fail**. The 12 are the same failures as the Phase 0 baseline (removed legacy chain: `test_recommend.py`, `test_connector_chat.py`, 2 in `test_prompt_size.py`, and `test_send_message.py::test_standalone_doctor_questions...`, which passes when run alone: it is hit by tests that replace `api.chat` globally). Not caused by this work. `vite build` OK.

## Phase 3 (2 Dec 2026): MedlinePlus ingestion

Scope: ingestion only. The chat flow, `kb_conditions`, `patient_records`, `doctor_directory` and `E5Embedder` are untouched; nothing in the agent imports the new modules.

### Real XML structure (read from `mplus_topics_2026-12-01.xml`, not assumed)
2033 records = 1017 English + 1016 Spanish; ids and URLs unique (English and Spanish titles collide, so `id` is the key). Topic attributes: `title url id language date-created meta-desc`. Children used: `also-called`, `see-reference`, `full-summary` (HTML, XML-escaped; h3/p/ul/li/table), `group`, `mesh-heading/descriptor`, `primary-institute`, `language-mapped-topic`. Not ingested (links only): `site`, `related-topic`, `other-language`, `qualifier`. 475 summaries end with `NIH: <institute>` (kept in text + `summary_attribution`). Only anomalies: Spanish "Dolor de pecho" has no summary (skipped, Spanish); English "Insomnia" has no `meta-desc` (warning). There is NO topic titled "Hypertension": it is "High Blood Pressure" (also-called includes Hypertension).

### Files (all under `medical-assistant/`)
- `backend/app/rag/medlineplus.py` parse + HTML-to-text + chunking (max 1400 chars, +200 slack for a heading / closing NIH line; English only; no translation; wording unchanged).
- `backend/app/rag/medlineplus_store.py` collection `medlineplus_topics`: deterministic ids `mplus:<topic id>:<n>`, upsert, skip unchanged (`content_hash`), delete stale, rebuild on model change.
- `backend/app/rag/medlineplus_ingest.py` CLI + JSON report (`backend/data/ingestion_reports/`) + 5-query probe + **meaning gate** (`semantic_check`).
- `backend/app/rag/source_documents/medlineplus/` the XML + `SOURCE_AND_ATTRIBUTION.md` (NLM terms: say the data is from MedlinePlus.gov, no logo, no implied endorsement, no images).
- `backend/tests/test_medlineplus.py` (29), `backend/tests/test_medlineplus_real_model.py` (6, skipped until the model + index exist). `RAG_SETUP.md` has a new section.

### Numbers on the real file (dry run + stand-in index)
1017 English topics ingested, 1016 Spanish skipped, 0 rejected; 3786 chunks = 2967 content (185-1599 chars, median 671) + 819 alias chunks ("Title. Also called: ..."). No summary text lost (checked block by block).

### Real-model results (owner's machine, 2 Dec 2026, multilingual-e5-small, CPU)
Ingestion: 2033 records read, 1017 English ingested, 1016 Spanish skipped, 0 rejected, 3786 chunks (2967 content + 819 aliases), added 3786, failed 0, 934.6 s (Latitude 5490, 4 cores, browser open). Re-runs skip unchanged chunks. Chroma folder about 33 MB or more.
Probe, expected topic rank (cosine of the best chunk): diabetes -> Diabetes #1 (0.924); asthma -> Asthma #1 (0.925); headache -> Headache #1 (0.908); fever -> Fever #1 (0.897); hypertension -> High Blood Pressure #1 (0.915). Real-model pytest: the 5 target-query tests PASS.
Meaning check, first version (7 mixed queries): 4/7, FAILED against its own pass mark of 5. Reading of the rows (mine, after the fact):
- English paraphrases are semantic: "wheezing and a tight chest" -> Asthma #2; "my head is pounding" -> Migraine, Concussion, Headache #3; "very high temperature with chills and sweating" -> Heat Illness, Sweat, Fever #3; "my blood pressure readings are too high" -> High Blood Pressure #2. One miss: "always thirsty and passing urine a lot, high blood sugar" -> Blood Glucose, Hyperglycemia, Overactive Bladder (sensible neighbours, but Diabetes not in the top 5).
- RAW ROMAN URDU DOES NOT RETRIEVE: "sar mein dard" -> Steatotic Liver Disease, Fifth Disease...; "bukhar" -> Mycobacterial Infections, Gas, Tuberculosis. multilingual-e5-small does not read romanised Urdu. My first failure message ("vectors are not semantic") was wrong; the gate had mixed English meaning with romanised Urdu.
Gate rebuilt (code change after seeing the data, disclosed): A = English paraphrases, needs 4/5 (stand-in scores 1/5); B = Urdu / Roman Urdu routed through phase 1 (`query_understanding` gives "headache"/"fever", the very strings measured above at #1), all must pass; raw non-English rank is printed, never judged. RE-RUN on the real model (owner, 2 Dec): SEMANTIC CHECK PASSED. A: English 4/5 (same rows as before, Diabetes paraphrase still the one miss). B: 'sar mein dard' -> headache #1, 'bukhar' -> fever #1, 'mujhe bukhar hai' -> fever #1, Urdu script 'سر میں درد' -> headache #1, all via phase 1. CORRECTION: the same run shows RAW Urdu-script text ALSO finds nothing in the top 5 (raw rank None), so my earlier statement that e5-small handles Urdu script was wrong for this English-only index: no raw non-English text (Roman Urdu or Urdu script) should be embedded. Always route through phase 1.
Consequence for phase 4: non-English patient text (Roman Urdu AND Urdu script) must NEVER be embedded raw. Phase 4 queries the index with the English canonical symptoms from phase 1 (`query_understanding.understand(...).symptoms`). Unknown complaints outside the symptom list (word list is about 25 symptoms) have no route to the index for Roman Urdu: needs a decision (extend the list, or translation of the query, which the owner has not approved).
Other observations: e5 cosines are bunched (0.85-0.93 even for unrelated topics: "asthma" #3 Asbestos 0.873 vs #1 0.925), so no absolute cut-off is usable yet: phase 5 needs a calibrated floor / top-1 margin. Boilerplate sections repeat across related topics ("What is diabetes?" in 5 diabetes topics, cosine 0.919-0.924), so phase 4 should rank by the topic's own title / aliases hit first and then read that topic's content chunks.

### Phase 3: what the owner must run (from `medical-assistant/backend`)
```
pip install -r requirements.txt            # chromadb + sentence-transformers (CPU torch first, see RAG_SETUP.md)
python -m app.rag.medlineplus_ingest       # downloads the model if needed, ingests, report, probe, SEMANTIC CHECK
pytest tests/test_medlineplus.py tests/test_medlineplus_real_model.py -v -rs
```
Done twice (results above), gate passes.

### Tests (sandbox, no torch)
Whole backend suite: 12 fail = the same known baseline set (see above); everything else passes; the real-model tests skip. Nothing new broke.

### Notes for phase 4 (not done)
Single-word queries mostly hit alias chunks (short, name-like). Plan: use any hit to identify the topic, then fetch that topic's `content` chunks as the evidence and cite `title` + `url` + "MedlinePlus.gov". The first query after a restart loads the model (seconds).

## Mandatory regression cases (plan phase 9) - state
- "mujhy bemari k baray ma batain" -> plain Roman Urdu message, no causes / percentages / doctor card / card / follow_up_question: PASS (`test_supervisor_example_gets_a_plain_roman_urdu_message`, phase 0 test)
- "I have a headache" -> plain question, no card / chip: PASS
- Patient answers -> earlier context kept, another question only if needed: PASS
- Emergency symptoms -> emergency response first, no clarification, no doctor cards: PASS
- Sufficient details -> medical response: PASS (the model is called once; SOURCES / evidence validation come with phases 3-5)
- Unsupported / low-evidence case -> no fabricated diagnosis, probabilities or citations: NOT YET (needs phases 3-5; probabilities are already removed)
- Patient-record and doctor-search regression: existing tests unchanged and passing (except the known 12).

## Decisions I made that you should confirm (the plan is silent)
1. Required information before a medical card = **symptom + duration**. Severity / onset are collected when stated but never asked. One constant: `REQUIRED_FIELDS` in `medical_safety.py`.
2. Emergency is a separate response type `emergency` (plan mode C), written by the server with no model call. The danger signs are exactly the ones already in the old reply prompt (chest pain, trouble breathing, fainting, severe bleeding, stroke signs, confusion, seizures, very high fever in a baby, cannot keep fluids down). I did NOT add suicide / self-harm signals: say if you want them. Negation ("no chest pain") is deliberately not handled: a false alarm is safe, a miss is not.
3. The old owner decision "show percentages as bars" (28 Nov) is reversed because the plan's non-negotiable rules say no percentage bars.
4. The Urdu / Roman Urdu clarification and emergency wording is a first draft: needs a native-speaker review (same as the Urdu in `lib/i18n.js`).
5. Symptom words come from a fixed list (about 25 symptoms x 3 languages). A complaint outside the list is not guessed: the patient is asked, and their answer is kept in their own words. Extending the list is a one-line change per symptom in `query_understanding.py`.
6. Existing tests were edited as listed above.

## Blocked / needs your input before phases 3-7
- Phase 3: MedlinePlus is chosen and its XML is in the repo. Still open: run the real-model ingestion + SEMANTIC CHECK on your machine. Other sources (NHS / WHO / CDC) are not decided.
- The 40-condition static knowledge base (`app/rag/knowledge_base.json`) is still not connected to the agent (phase 4).
- Phase 9: the 150-200 case evaluation set needs the patient-style wording you want covered (Roman Urdu especially).

## Next
Owner decides the unknown-non-English-complaint question (extend the symptom list, or approve query translation), approves phase 4 -> 5 (grounding, with calibration); then 6, 7, 9.
