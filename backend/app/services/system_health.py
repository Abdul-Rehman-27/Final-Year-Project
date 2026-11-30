"""Live health checks for the admin Knowledge Base screen: FastAPI server, PostgreSQL, Medical Assistant, vector database.

Read-only toward every service. Results are stored in PostgreSQL (`system_health_checks`) by a background task so the screen can show
24 hour uptime and recent checks. Nothing here changes existing behaviour; a failure in this module never reaches other features.
"""
import asyncio
import logging
import platform
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.system_health import SystemHealthCheck
from app.services.medical_assistant_client import MedicalAssistantError, request

log = logging.getLogger(__name__)
STARTED_AT = time.time()
SERVICES = ("api", "database", "assistant", "vector")
RETENTION_DAYS = 7
SLOW_MS = 1500  # a reachable service slower than this is "degraded"


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def check_api() -> dict:
    return {"service": "api", "status": "up", "latency_ms": 0,
            "detail": {"uptime_seconds": int(time.time() - STARTED_AT), "version": "0.1.0", "python": platform.python_version()}}


def check_database(db: Session) -> dict:
    start = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        latency = _ms(start)
        detail = {"dialect": db.get_bind().dialect.name}
        if db.get_bind().dialect.name == "postgresql":
            try:
                detail["version"] = (db.execute(text("SHOW server_version")).scalar() or "").split(" ")[0]
                detail["size_mb"] = round((db.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0) / 1048576, 1)
                detail["connections"] = int(db.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")).scalar() or 0)
            except Exception:  # extra facts are optional; the SELECT 1 above already proved the connection
                db.rollback()
        return {"service": "database", "status": "degraded" if latency > SLOW_MS else "up", "latency_ms": latency, "detail": detail}
    except Exception as exc:
        db.rollback()
        return {"service": "database", "status": "down", "latency_ms": None, "detail": {"error": type(exc).__name__}}


async def _assistant_get(path: str) -> tuple[dict | None, int | None, str | None]:
    start = time.perf_counter()
    try:
        data = await request("GET", path, timeout=5)
        return data, _ms(start), None
    except MedicalAssistantError as exc:
        return None, None, str(getattr(exc, "status_code", None) or "unreachable")


async def check_assistant_and_vector() -> list[dict]:
    (health, h_ms, h_err), (vec, v_ms, v_err) = await asyncio.gather(_assistant_get("/api/v1/health"), _assistant_get("/api/v1/health/vector"))
    if health is None:
        assistant = {"service": "assistant", "status": "down", "latency_ms": None, "detail": {"error": h_err}}
        vector = {"service": "vector", "status": "unknown", "latency_ms": None, "detail": {"error": "assistant_unreachable"}}
        return [assistant, vector]
    assistant = {"service": "assistant", "status": "degraded" if h_ms > SLOW_MS else "up", "latency_ms": h_ms, "detail": {}}
    if vec is None:
        # 404 = an older assistant build without the vector endpoint; anything else = the endpoint failed.
        vector = {"service": "vector", "status": "unknown", "latency_ms": None, "detail": {"error": "endpoint_missing" if v_err == "404" else (v_err or "failed")}}
    else:
        status = vec.get("status")
        mapped = {"ok": "up", "not_indexed": "degraded", "disabled": "unknown"}.get(status, "down")
        vector = {"service": "vector", "status": mapped, "latency_ms": vec.get("latency_ms"),
                  "detail": {k: vec.get(k) for k in ("engine", "path_exists", "collections", "total_vectors", "reason", "error") if vec.get(k) is not None}}
    return [assistant, vector]


async def check_all(db: Session) -> list[dict]:
    results = [check_api(), check_database(db)]
    try:
        results += await check_assistant_and_vector()
    except Exception as exc:  # never let one bad check break the screen
        log.warning("system health: assistant check failed (%s)", type(exc).__name__)
        results += [{"service": "assistant", "status": "unknown", "latency_ms": None, "detail": {"error": type(exc).__name__}},
                    {"service": "vector", "status": "unknown", "latency_ms": None, "detail": {"error": type(exc).__name__}}]
    return results


def record(db: Session, results: list[dict]) -> None:
    now = datetime.now(timezone.utc)
    for r in results:
        db.add(SystemHealthCheck(service=r["service"], status=r["status"], latency_ms=r["latency_ms"], detail=r["detail"], checked_at=now))
    db.execute(delete(SystemHealthCheck).where(SystemHealthCheck.checked_at < now - timedelta(days=RETENTION_DAYS)))
    db.commit()


def history(db: Session, service: str) -> dict:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    total = db.scalar(select(func.count()).select_from(SystemHealthCheck).where(SystemHealthCheck.service == service, SystemHealthCheck.checked_at >= since)) or 0
    good = db.scalar(select(func.count()).select_from(SystemHealthCheck).where(SystemHealthCheck.service == service, SystemHealthCheck.checked_at >= since, SystemHealthCheck.status.in_(("up", "degraded")))) or 0
    incident = db.scalar(select(func.max(SystemHealthCheck.checked_at)).where(SystemHealthCheck.service == service, SystemHealthCheck.status == "down"))
    recent = db.scalars(select(SystemHealthCheck.status).where(SystemHealthCheck.service == service).order_by(SystemHealthCheck.id.desc()).limit(20)).all()
    return {"uptime_24h": round(good * 100 / total, 1) if total else None, "checks_24h": total,
            "last_incident_at": incident.isoformat() if incident else None, "recent": list(reversed(recent))}


def overall(results: list[dict]) -> str:
    statuses = {r["status"] for r in results}
    core_down = any(r["status"] == "down" for r in results)
    if core_down:
        return "down" if any(r["service"] in ("api", "database") and r["status"] == "down" for r in results) else "degraded"
    return "degraded" if statuses & {"degraded", "unknown"} else "operational"


async def monitor_system_health():
    """Background loop: one check per minute, stored in PostgreSQL. Errors are logged and the loop keeps going."""
    await asyncio.sleep(5)
    while True:
        db = SessionLocal()
        try:
            record(db, await check_all(db))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            db.rollback()
            log.warning("system health monitor: %s", type(exc).__name__)
        finally:
            db.close()
        await asyncio.sleep(60)
