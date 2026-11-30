from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.user import User
from app.services import system_health as sh

router = APIRouter(prefix="/admin", tags=["admin system health"])

NAMES = {"api": "FastAPI server", "database": "PostgreSQL database", "assistant": "Medical Assistant service", "vector": "Vector database (ChromaDB)"}


@router.get("/system-health")
async def system_health(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """Run the checks now and return them with 24 hour uptime and the last 20 stored results per service (admin only)."""
    results = await sh.check_all(db)
    components = []
    for r in results:
        try:
            hist = sh.history(db, r["service"])
        except Exception:  # history is a bonus; live status must still show
            db.rollback()
            hist = {"uptime_24h": None, "checks_24h": 0, "last_incident_at": None, "recent": []}
        components.append({"id": r["service"], "name": NAMES[r["service"]], **r, **hist})
    return {"checked_at": datetime.now(timezone.utc).isoformat(), "overall": sh.overall(results), "components": components}
