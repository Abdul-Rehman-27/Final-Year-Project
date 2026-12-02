# RAG retrieval: multilingual-e5-small + ChromaDB

## Status: read this first

| Item | Status |
|---|---|
| ChromaDB indexing, storage, search, fallback, logging, isolation | Tested (21 tests, using a test-only stand-in embedder) |
| Original 49 backend tests | Pass |
| `E5Embedder` contract: official model id, `query:`/`passage:` prefixes, normalised vectors | Tested against a stub of sentence-transformers |
| **Semantic retrieval with the genuine `intfloat/multilingual-e5-small`** (English, Urdu, Roman Urdu) | **NOT VERIFIED.** The model could not be downloaded where this was built. |
| **Score calibration** (`RAG_SCORE_FLOOR` / `RAG_SCORE_CEIL`) | **Provisional guess.** Must be measured with the real model (step 4). |

Until you complete steps 2 to 5 below, nobody should claim semantic RAG is verified. Until the model is installed and the index is built, the app keeps working through the **keyword fallback**, and says so in the log.

## What changed

Only the retrieval component. `knowledge_base.json`, the doctor/slot lookup, doctor cards, emergency handling and the API are untouched.

| File | Role |
|---|---|
| `app/rag/retrieve.py` | `retrieve(query, k)`: vector search first, original keyword matching as runtime fallback. Same return shape (`[{entry, score}]`, plus `method`). |
| `app/rag/embedder.py` | `E5Embedder`: `intfloat/multilingual-e5-small`, adds the required `query: ` / `passage: ` prefixes. |
| `app/rag/vector_store.py` | ChromaDB persistent index, staleness detection, semantic search. Only knowledge-base text is indexed. Doctors and slots are never embedded. |
| `app/rag/index.py` | `python -m app.rag.index`: downloads the model, builds the index, self-tests. |
| `app/rag/probe.py` | `python -m app.rag.probe`: shows real scores and suggests calibration values. |
| `tests/test_rag_vector.py` | Plumbing tests (stand-in embedder). |
| `tests/test_rag_real_model.py` | Real-model tests in English, Urdu and Roman Urdu. Auto-skipped until the model is available. |
| `tests/rag_test_embedder.py` | The test-only stand-in. Lives outside `app/`; the code refuses it outside pytest. |

Index layout: 40 conditions become 406 passages (one per alias, one per condition name, one summary per condition). A condition scores by its best passage.

## Setup on your machine (from `medical-assistant/backend`)

```bash
# 1. Install dependencies (a virtual environment is recommended).
#    Optional but recommended: CPU-only PyTorch first. The default Linux wheel pulls ~2.5 GB of CUDA libraries.
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

# 2. Download the model (~470 MB, once) and build the index
python -m app.rag.index

# 3. Confirm the real vector path works (prints real cosine scores; never falls back)
python -m app.rag.probe "chest pain" "سینے میں درد" "seene mein dard"

# 4. CALIBRATE the confidence threshold with the real model (see below)
python -m app.rag.probe

# 5. Run the real-model tests
pytest tests/test_rag_real_model.py -v -rs
```

Step 2 prints the model load time, passage count, and a three-query self-test through the real vector path. If it fails it says why and exits non-zero. It never silently substitutes keyword matching.

**Offline machine:** download the model folder elsewhere, copy it over, then `E5_MODEL_PATH=/path/to/multilingual-e5-small python -m app.rag.index` and run the server with the same variable set.

### Step 4: calibration (important)

The old `recommend.py` (removed in phase 6b) treated a retrieval score of 0.3 or more as confident. e5 cosine similarities are bunched high, so `retrieve.py` rescales them: `(cosine - FLOOR) / (CEIL - FLOOR)`, clamped to 0..1. The defaults (0.80 and 0.92, so "confident" is cosine 0.836) are **a guess made without the model**. `python -m app.rag.probe` measures the real gap between medical and non-medical text and prints the two values to use, for example:

```
RAG_SCORE_FLOOR=0.790
RAG_SCORE_CEIL=0.92
```

Set them in the environment (or `medical-assistant/.env`) of the server and of pytest. If the probe prints "no clean gap", tell me and we will tune the knowledge-base aliases or the approach. Do not just push the numbers around.

**Existing tests with the model installed:** once the model and index exist, the knowledge-base tests go through the vector path too, so they depend on this calibration. If one fails after you install the model, it is almost certainly calibration; recalibrate before suspecting the code.

## Running and logging

Start the assistant as usual. Every retrieval logs which method answered (never the patient's text):

```
INFO: RAG retrieval method=vector model=intfloat/multilingual-e5-small query_chars=27 top='Coronary artery disease / angina' score=0.81 cosine=0.9
WARNING: RAG vector retrieval unavailable, using keyword fallback for the next 300s. OSError: ...
INFO: RAG retrieval method=keyword_fallback reason=OSError: ... query_chars=27 top=... score=...
```

`method=keyword_fallback` means the model or ChromaDB failed; the reason is in the log. After a failure the vector path is retried every 300 seconds.

At runtime the model loads from the local cache only (no surprise download mid-chat). The first request after a restart loads the model (a few seconds); the index is reused from disk and rebuilt automatically if `knowledge_base.json` or the model changes.

| Variable | Default | Purpose |
|---|---|---|
| `RAG_REQUIRE_VECTOR` | `0` | `1` = raise on vector failure instead of falling back (for proving the vector path) |
| `RAG_CHROMA_PATH` | `backend/data/chroma` | ChromaDB storage folder |
| `E5_MODEL_PATH` | unset | Local copy of the model |
| `E5_ALLOW_DOWNLOAD` | `0` | Allow runtime download (the index command allows it itself) |
| `E5_DEVICE` | `cpu` | `cpu` / `cuda` / `mps` |
| `RAG_SCORE_FLOOR`, `RAG_SCORE_CEIL` | `0.80`, `0.92` | Calibration, see above |

Check index freshness without loading the model: `python -m app.rag.index --check`. Force a rebuild: `python -m app.rag.index --rebuild`.

## Docker

`docker/api/Dockerfile` installs CPU-only PyTorch first and points `HF_HOME` and `RAG_CHROMA_PATH` at `/app/medical-assistant/backend/data`; `docker-compose.yml` mounts that folder as the `rag_data` volume. These Docker edits are **untested** (they could not be built where this was written). Build the model cache and index once after the first start:

```bash
docker compose up --build -d
docker compose exec api sh -c "cd /app/medical-assistant/backend && python -m app.rag.index"
docker compose restart api
```

Until that command succeeds, the container runs on the keyword fallback and logs `method=keyword_fallback`. Check with `docker compose logs api | grep "RAG retrieval"`. The container needs internet access to huggingface.co for that one command.

## Record search index (phase 6)

Separate from the knowledge-base index. After `python -m app.rag.index` has downloaded the model, build the record and doctor collections with `python -m app.record_sync` (needs `HOSPITAL_DATABASE_URL`), then set `RECORD_SEARCH_ENABLED=true`. Re-run it on a schedule. `python -m app.record_sync --check` shows how many vectors each collection holds without loading the model. `RECORD_SEARCH_MIN_SCORE` is not calibrated for the real model yet: leave it at 0 until you have looked at real scores.

## Safety notes

- The stand-in embedder (`tests/rag_test_embedder.py`) is spelling-based, not a language model. The retriever refuses it when pytest is not running, and an index built with it carries a different model name, so it is never mistaken for a real-model index.
- This is triage guidance retrieval, not diagnosis. Emergency handling is unchanged.

## MedlinePlus knowledge index (phase 3)

A second, separate collection (`medlineplus_topics`) holds the English MedlinePlus health topics. It is **not connected to the chat flow yet** (phase 4). Nothing above changes: `kb_conditions`, `patient_records` and `doctor_directory` are never read or written by it.

```bash
# from medical-assistant/backend, after the model is installed (see Setup above)
python -m app.rag.medlineplus_ingest --dry-run     # parse + chunk + report, no model, no ChromaDB
python -m app.rag.medlineplus_ingest               # embed with multilingual-e5-small, store, write the report, probe five queries
python -m app.rag.medlineplus_ingest --probe-only --query "high blood pressure"
pytest tests/test_medlineplus.py tests/test_medlineplus_real_model.py -v -rs
```

The XML goes in `app/rag/source_documents/medlineplus/` (newest `mplus_topics_*.xml` is used). Re-running is safe: chunk ids are `mplus:<topic id>:<n>`, writes are upserts, unchanged chunks are not re-embedded, vanished chunks are deleted, and a model change rebuilds the collection. Reports go to `backend/data/ingestion_reports/`. Source terms and attribution: `app/rag/source_documents/medlineplus/SOURCE_AND_ATTRIBUTION.md`.


## Phase 4: `search_medical_knowledge` (optional, off by default)

Needs the phase 3 index (`python -m app.rag.medlineplus_ingest`). Switch it on in `medical-assistant/.env`:

```
MEDICAL_KB_ENABLED=true
# optional, provisional until phase 5 calibration:
# MEDICAL_KB_MIN_SIMILARITY=0.88
# MEDICAL_KB_MAX_TOPICS=2
# MEDICAL_KB_CHUNKS_PER_TOPIC=2
# MEDICAL_KB_MAX_CHARS=3200
```
If chromadb, the model or the index is missing the tool is simply not offered and the chat works as before. Non-English patient text is never embedded: the server queries with the English symptom names found by `query_understanding`.
