import httpx

from app.core.config import settings


class MedicalAssistantError(Exception):
    pass


class SummaryTimeoutError(MedicalAssistantError):
    """The summary took too long (portal wait ran out, or the assistant answered 504). Maps to SUMMARY_TIMEOUT (504)."""


def _headers() -> dict[str, str]:
    return {"X-API-Key": settings.MEDICAL_ASSISTANT_API_KEY} if settings.MEDICAL_ASSISTANT_API_KEY else {}


async def request(method: str, path: str, *, json: dict | None = None, params: dict | None = None, timeout: float | None = 120):
    try:
        async with httpx.AsyncClient(base_url=settings.MEDICAL_ASSISTANT_URL.rstrip("/"), timeout=timeout) as client:
            response = await client.request(method, path, json=json, params=params, headers=_headers())
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        detail = (exc.response.text or "").strip().replace("\n", " ")[:300]
        err = MedicalAssistantError(f"Medical Assistant returned HTTP {exc.response.status_code}: {detail or 'no error details'}")
        err.status_code = exc.response.status_code
        raise err from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise MedicalAssistantError(f"Medical Assistant request failed: {type(exc).__name__}") from exc


async def get_service_status():
    try:
        status = await request("GET", "/api/v1/health")
        return {"available": True, "status": status}
    except MedicalAssistantError:
        return {"available": False, "status": None}
async def summarize_text(patient_id: str, filename: str, text: str) -> dict:
    """Request the existing medical-assistant summary service without logging PHI."""
    headers = {"X-API-Key": settings.MEDICAL_ASSISTANT_API_KEY} if settings.MEDICAL_ASSISTANT_API_KEY else {}
    try:
        async with httpx.AsyncClient(base_url=settings.MEDICAL_ASSISTANT_URL.rstrip("/"), timeout=60) as client:
            response = await client.post("/api/v1/summaries", data={"patient_id": patient_id}, files={"file": (filename, text.encode("utf-8"), "text/plain")}, headers=headers)
            response.raise_for_status()
            fields = response.json()["fields"]
            if not isinstance(fields, dict): raise ValueError("invalid fields")
            return fields
    except Exception as exc:
        raise MedicalAssistantError("summary unavailable") from exc


async def summarize_patient(patient_id: str, doctor_id: str, appointment_id: str | None = None) -> dict:
    """Use the independent records-to-Markdown summarizer without exposing PHI in logs.

    A timeout (httpx timeout, or HTTP 504 from the assistant) raises SummaryTimeoutError; any other failure
    raises MedicalAssistantError.
    """
    try:
        result = await request("POST", "/api/v1/summaries/by-patient", json={
            "patient_id": str(patient_id), "doctor_id": str(doctor_id),
            "appointment_id": str(appointment_id) if appointment_id is not None else None,
        }, timeout=settings.SUMMARY_TIMEOUT_SECONDS)
        if not isinstance(result.get("fields"), dict): raise ValueError("invalid fields")
        return result
    except SummaryTimeoutError:
        raise
    except MedicalAssistantError as exc:
        if exc.__cause__ is not None and isinstance(exc.__cause__, httpx.TimeoutException) or getattr(exc, "status_code", None) == 504:
            raise SummaryTimeoutError("summary timed out") from exc
        raise
    except Exception as exc:
        raise MedicalAssistantError("summary unavailable") from exc


async def analyse_history(patient_id: str, complaint: str, mode: str = "rag_kg", provider: str | None = None, model: str | None = None) -> dict:
    """Doctor decision support: past events that could be connected to a new complaint (assistant /history/relevant-events)."""
    body = {"patient_id": str(patient_id), "complaint": complaint, "mode": mode, **({"provider": provider, "model": model} if provider and model else {})}
    result = await request("POST", "/api/v1/history/relevant-events", json=body, timeout=settings.SUMMARY_TIMEOUT_SECONDS)
    if not isinstance(result.get("links"), list): raise MedicalAssistantError("invalid history reply")
    return result


async def summarize_history_text(patient_id: str, fmt: str, diagnoses: list[dict]) -> dict:
    """Whole-history summary in a chosen format (assistant /history/summary)."""
    result = await request("POST", "/api/v1/history/summary", json={"patient_id": str(patient_id), "format": fmt, "diagnoses": diagnoses}, timeout=settings.SUMMARY_TIMEOUT_SECONDS)
    if not isinstance(result.get("text"), str): raise MedicalAssistantError("invalid history summary reply")
    return result
