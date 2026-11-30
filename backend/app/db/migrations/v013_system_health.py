"""System health history: creates `system_health_checks` (idempotent; touches no existing table)."""
from app.db.session import Base
from app.models.system_health import SystemHealthCheck


def upgrade(engine):
    SystemHealthCheck.__table__.create(bind=engine, checkfirst=True)
