"""Admin system-health endpoint: live checks, role guard, stored history."""
import pytest

from app.models.system_health import SystemHealthCheck
from app.services import system_health as sh
from app.services.medical_assistant_client import MedicalAssistantError


def fake_request(vector=None, assistant_ok=True):
    async def fake(method, path, **kw):
        if not assistant_ok:
            raise MedicalAssistantError("down")
        if path.endswith("/health/vector"):
            if vector is None:
                err = MedicalAssistantError("404"); err.status_code = 404; raise err
            return vector
        return {"status": "ok"}
    return fake


OK_VECTOR = {"status": "ok", "engine": "chromadb", "path_exists": True, "latency_ms": 12, "total_vectors": 40,
             "collections": [{"name": "kb_conditions", "count": 40}]}


def test_requires_admin(world):
    patient = world.user("patient")
    assert world.client.get("/api/v1/admin/system-health").status_code in (401, 403)
    assert world.client.get("/api/v1/admin/system-health", headers=world.headers(patient)).status_code == 403


def test_all_up(world, monkeypatch):
    monkeypatch.setattr(sh, "request", fake_request(OK_VECTOR))
    admin = world.user("admin")
    body = world.client.get("/api/v1/admin/system-health", headers=world.headers(admin)).json()
    by_id = {c["id"]: c for c in body["components"]}
    assert body["overall"] == "operational"
    assert {c: by_id[c]["status"] for c in by_id} == {"api": "up", "database": "up", "assistant": "up", "vector": "up"}
    assert by_id["vector"]["detail"]["total_vectors"] == 40


def test_assistant_down_marks_vector_unknown(world, monkeypatch):
    monkeypatch.setattr(sh, "request", fake_request(assistant_ok=False))
    admin = world.user("admin")
    body = world.client.get("/api/v1/admin/system-health", headers=world.headers(admin)).json()
    by_id = {c["id"]: c for c in body["components"]}
    assert by_id["assistant"]["status"] == "down" and by_id["vector"]["status"] == "unknown"
    assert by_id["api"]["status"] == "up" and by_id["database"]["status"] == "up"
    assert body["overall"] == "degraded"


def test_old_assistant_without_vector_endpoint(world, monkeypatch):
    monkeypatch.setattr(sh, "request", fake_request(vector=None))
    admin = world.user("admin")
    by_id = {c["id"]: c for c in world.client.get("/api/v1/admin/system-health", headers=world.headers(admin)).json()["components"]}
    assert by_id["assistant"]["status"] == "up" and by_id["vector"]["status"] == "unknown"
    assert by_id["vector"]["detail"]["error"] == "endpoint_missing"


def test_empty_index_is_degraded(world, monkeypatch):
    monkeypatch.setattr(sh, "request", fake_request({"status": "not_indexed", "engine": "chromadb", "reason": "no_vectors", "collections": [], "total_vectors": 0}))
    admin = world.user("admin")
    by_id = {c["id"]: c for c in world.client.get("/api/v1/admin/system-health", headers=world.headers(admin)).json()["components"]}
    assert by_id["vector"]["status"] == "degraded"


def test_record_and_history(world, monkeypatch):
    import asyncio
    monkeypatch.setattr(sh, "request", fake_request(OK_VECTOR))
    results = asyncio.run(sh.check_all(world.db))
    sh.record(world.db, results)
    sh.record(world.db, [{**r, "status": "down"} if r["service"] == "vector" else r for r in results])
    assert world.db.query(SystemHealthCheck).count() == 8
    hist = sh.history(world.db, "vector")
    assert hist["uptime_24h"] == 50.0 and hist["recent"] == ["up", "down"] and hist["last_incident_at"]
    admin = world.user("admin")
    body = world.client.get("/api/v1/admin/system-health", headers=world.headers(admin)).json()
    assert next(c for c in body["components"] if c["id"] == "api")["uptime_24h"] == 100.0
