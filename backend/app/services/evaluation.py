import asyncio
import re
import time
from datetime import timezone

from fastapi import HTTPException
from sqlalchemy import select
from app.models.evaluation import BenchmarkQuery, EvaluationRun
from app.db.session import SessionLocal
from app.core.config import settings
from app.models.portal import PortalLabReport, PortalPatientAllergy, PortalPrescription
from app.models.user import User
from app.services.medical_assistant_client import MedicalAssistantError, request
from app.models.evaluation import utcnow

RUN_TASKS: dict[int, asyncio.Task] = {}


def launch_run(run_id: int, provider: str, model: str):
    task = asyncio.create_task(run_evaluation_background(run_id, provider, model))
    RUN_TASKS[run_id] = task

    def remove_task(done_task):
        if RUN_TASKS.get(run_id) is done_task:
            RUN_TASKS.pop(run_id, None)

    task.add_done_callback(remove_task)
    return task


def normalized(value: str) -> str:
    return " ".join(re.sub(r"[^\w\u0600-\u06ff]+", " ", value.casefold()).split())


def rouge_l(reference: str, prediction: str) -> float:
    left, right = normalized(reference).split(), normalized(prediction).split()
    if not left or not right:
        return 0.0
    previous = [0] * (len(right) + 1)
    for token in left:
        current = [0]
        for index, other in enumerate(right, 1):
            current.append(previous[index - 1] + 1 if token == other else max(previous[index], current[-1]))
        previous = current
    lcs = previous[-1]
    precision, recall = lcs / len(right), lcs / len(left)
    return round(2 * precision * recall / (precision + recall), 3) if precision + recall else 0.0


MISSING_TEXT = "not documented in the provided records"


def summarizer_scores(fields: dict, source_text: str, recorded: dict) -> dict:
    """Score one generated patient summary against the records it was written from (text matching, no model involved).

    rougeL: ROUGE-L F1 between the source records text and the summary text.
    coverage: share of the recorded medicines, lab/radiology tests and allergies named anywhere in the summary.
    allergyRecall: share of the recorded allergies named in the summary's allergies field.
    A score is None when the patient has nothing recorded to check it against.
    """
    values = {key: str(value or "") for key, value in (fields or {}).items()}
    summary_text = "\n".join(value for value in values.values() if normalized(value) != MISSING_TEXT)
    haystack = normalized(summary_text)
    allergy_haystack = normalized(values.get("allergies", ""))
    named = lambda item, text: bool(normalized(item)) and normalized(item) in text
    medicines, tests, allergies = (recorded.get(key) or [] for key in ("medicines", "tests", "allergies"))
    items = [*medicines, *tests, *allergies]
    return {
        "rougeL": rouge_l(source_text, summary_text) if summary_text.strip() else 0.0,
        "coverage": round(sum(named(item, haystack) for item in items) / len(items), 3) if items else None,
        "allergyRecall": round(sum(named(item, allergy_haystack) for item in allergies) / len(allergies), 3) if allergies else None,
        "recordedItems": len(items), "recordedAllergies": len(allergies),
    }


def average(values):
    values = [value for value in values if value is not None]
    return round(sum(values) / len(values), 3) if values else None


def aggregate_summarizer(state: dict) -> dict:
    ok = [row for row in state.get("patients", []) if not row.get("error")]
    return {**state, "rougeL": average(row.get("rougeL") for row in ok), "coverage": average(row.get("coverage") for row in ok),
            "allergyRecall": average(row.get("allergyRecall") for row in ok)}


def patient_overview(db, patient_ids: list[int] | None = None) -> list[dict]:
    """Active patients with how much recorded data each has (shown in the benchmark screen's patient picker)."""
    from sqlalchemy import func
    query = select(User).where(User.role == "patient", User.is_active.is_(True)).order_by(User.full_name, User.id)
    if patient_ids is not None:
        query = query.where(User.id.in_(patient_ids))
    users = db.scalars(query).all()
    count = lambda model, *extra: dict(db.execute(select(model.patient_id, func.count()).where(*extra).group_by(model.patient_id)).all())
    prescriptions = count(PortalPrescription)
    reports = count(PortalLabReport, PortalLabReport.status == "ready")
    allergies = count(PortalPatientAllergy, PortalPatientAllergy.deleted_at.is_(None))
    return [{"id": u.id, "name": u.full_name, "email": u.email, "prescriptions": prescriptions.get(u.id, 0),
             "reports": reports.get(u.id, 0), "allergies": allergies.get(u.id, 0)} for u in users]


async def run_summarizer_evaluation(db, run, provider: str, model: str) -> None:
    """Summarize each chosen patient with the run's model and score it. One patient failing never fails the run."""
    state = dict(run.summarizer or {})
    ids = list(state.get("patientIds") or [])
    if not ids:
        return
    done = {row["patientId"] for row in state.get("patients", []) if not row.get("error")}
    names = {row["id"]: row["name"] for row in patient_overview(db, ids)}
    state["patients"] = [row for row in state.get("patients", []) if not row.get("error")]
    state["total"] = len(ids)
    for patient_id in ids:
        if patient_id in done:
            continue
        run.current_query = f"Clinical summarizer: patient #{patient_id}"
        run.current_query_started_at = utcnow()
        db.commit()
        row = {"patientId": patient_id, "name": names.get(patient_id, f"#{patient_id}")}
        try:
            reply = await request("POST", "/api/v1/evaluation/summarize-patient",
                                  json={"patient_id": str(patient_id), "provider": provider, "model": model},
                                  timeout=settings.SUMMARY_TIMEOUT_SECONDS)
            row.update(summarizer_scores(reply.get("fields"), reply.get("markdown") or "", reply.get("recorded") or {}))
            row["truncated"] = bool(reply.get("truncated"))
        except MedicalAssistantError as exc:
            row["error"] = str(exc)[:300]
        state["patients"] = [*state["patients"], row]
        run.summarizer = aggregate_summarizer(state)
        db.commit()
    run.summarizer = aggregate_summarizer(state)
    db.commit()


def query_dict(row: BenchmarkQuery) -> dict:
    return {"id": row.id, "lang": row.lang, "category": row.category, "query": row.query, "truth": row.truth}


def run_dict(run: EvaluationRun) -> dict:
    created = run.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return {"id": run.id, "createdAt": created.isoformat(), "provider": run.provider, "model": run.model,
            "results": run.results, "summarizer": run.summarizer, "status": run.status,
            "totalQueries": run.total_queries, "completedQueries": run.completed_queries,
            "currentQuery": run.current_query, "startedAt": run.started_at.isoformat() if run.started_at else None,
            "currentQueryStartedAt": run.current_query_started_at.isoformat() if run.current_query_started_at else None,
            "finishedAt": run.finished_at.isoformat() if run.finished_at else None,
            "durationMs": run.duration_ms, "error": run.error}


async def available_models() -> dict:
    try:
        health = await request("GET", "/api/v1/health")
    except MedicalAssistantError as exc:
        raise HTTPException(503, "Medical Assistant model service is unavailable.") from exc
    models = health.get("models", {})
    primary = models.get("primary", {})
    fallback = models.get("fallback", {})
    return {
        "groq": primary.get("models", []) if primary.get("connected") else [],
        "ollama": fallback.get("models", []) if fallback.get("connected") else [],
    }


async def run_evaluation_background(run_id: int, provider: str, model: str):
    """Run queries serially and persist each answer so the admin UI can poll live progress."""
    db = SessionLocal()
    started = time.monotonic()
    base_duration_ms = 0
    try:
        run = db.get(EvaluationRun, run_id)
        if run is None or run.status not in {"queued", "running"}:
            return
        queries = db.scalars(select(BenchmarkQuery).order_by(BenchmarkQuery.id)).all()
        # Older runs could save an empty answer as completed; discard those rows when resuming.
        run.results = [result for result in (run.results or []) if str(result.get("predicted", "")).strip()]
        labels_by_category: dict[str, list[str]] = {}
        for item in queries:
            labels_by_category.setdefault(item.category, [])
            if item.truth not in labels_by_category[item.category]:
                labels_by_category[item.category].append(item.truth)
        completed_ids = {result.get("queryId") for result in run.results}
        run.completed_queries = len(completed_ids)
        run.status = "running"
        run.total_queries = max(run.total_queries, len(queries) + len(completed_ids - {item.id for item in queries}))
        run.started_at = utcnow()
        base_duration_ms = run.duration_ms or 0
        db.commit()

        for item in queries:
            if item.id in completed_ids:
                continue
            query_started = time.monotonic()
            run.current_query = item.query
            run.current_query_started_at = utcnow()
            db.commit()
            try:
                reply = await request("POST", "/api/v1/evaluation/respond", json={
                    "query": item.query, "language": item.lang, "category": item.category,
                    "provider": provider, "model": model, "labels": labels_by_category[item.category],
                }, timeout=None)
            except MedicalAssistantError as exc:
                run.status = "failed"
                run.error = f"The selected model could not answer query {item.id}: {exc}"
                run.finished_at = utcnow()
                run.duration_ms = base_duration_ms + round((time.monotonic() - started) * 1000)
                db.commit()
                return
            predicted = (reply.get("answer") or "").strip()
            duration_ms = round((time.monotonic() - query_started) * 1000)
            if not predicted or reply.get("finish_reason") == "length":
                reason = "empty response" if not predicted else "response was cut off by the output limit"
                run.status = "failed"
                run.error = f"Query {item.id} returned {reason}; it was not recorded. Resume the run to retry it."
                run.finished_at = utcnow()
                run.duration_ms = base_duration_ms + round((time.monotonic() - started) * 1000)
                db.commit()
                return
            run.results = [*run.results, {
                "queryId": item.id, "lang": item.lang, "category": item.category,
                "query": item.query, "truth": item.truth, "predicted": predicted,
                "modelResponse": reply.get("model_response") or predicted,
                "explanation": reply.get("explanation") or "",
                "confidence": reply.get("confidence"),
                "confidenceCandidates": reply.get("confidence_candidates") or [],
                "correct": normalized(predicted) == normalized(item.truth),
                "rougeL": rouge_l(item.truth, predicted), "durationMs": duration_ms,
            }]
            run.completed_queries += 1
            run.duration_ms = base_duration_ms + round((time.monotonic() - started) * 1000)
            db.commit()

        await run_summarizer_evaluation(db, run, provider, model)
        run.status = "completed"
        run.current_query = ""
        run.finished_at = utcnow()
        run.duration_ms = base_duration_ms + round((time.monotonic() - started) * 1000)
        db.commit()
    except asyncio.CancelledError:
        db.rollback()
        run = db.get(EvaluationRun, run_id)
        if run:
            run.status = "cancelled"
            run.current_query = ""
            run.current_query_started_at = None
            run.finished_at = utcnow()
            run.error = None
            run.duration_ms = base_duration_ms + round((time.monotonic() - started) * 1000)
            db.commit()
    except Exception:
        db.rollback()
        run = db.get(EvaluationRun, run_id)
        if run:
            run.status = "failed"
            run.error = "An unexpected error interrupted this evaluation."
            run.finished_at = utcnow()
            run.duration_ms = base_duration_ms + round((time.monotonic() - started) * 1000)
            db.commit()
    finally:
        db.close()


HISTORY_MODES = ("llm", "rag", "rag_kg")


def history_case_scores(predicted: list[str], relevant: list[str]) -> dict:
    """Precision / recall / F1 of the events the system linked against the doctor-marked relevant events (an empty side counts as perfect only when both are empty)."""
    pred, rel = set(predicted), set(relevant)
    hit = len(pred & rel)
    precision = hit / len(pred) if pred else (1.0 if not rel else 0.0)
    recall = hit / len(rel) if rel else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}


async def run_history_comparison(cases, provider: str, model: str) -> dict:
    """Plain LLM vs LLM + retrieval vs LLM + retrieval + knowledge table, on the same annotated cases. A failed call counts as no prediction."""
    out = {}
    for mode in HISTORY_MODES:
        rows = []
        for case in cases:
            try:
                reply = await request("POST", "/api/v1/history/relevant-events", timeout=settings.SUMMARY_TIMEOUT_SECONDS,
                                      json={"patient_id": str(case.patient_id), "complaint": case.complaint, "mode": mode, "provider": provider, "model": model})
                predicted, error = [l["event_id"] for l in reply.get("links", []) if l.get("confidence") != "unlikely"], None
            except MedicalAssistantError as exc:
                predicted, error = [], str(exc)[:200]
            rows.append({"caseId": case.id, "predicted": predicted, "error": error, **history_case_scores(predicted, case.relevant_event_ids or [])})
        out[mode] = {"cases": rows, **{k: average(r[k] for r in rows) for k in ("precision", "recall", "f1")}}
    return out
