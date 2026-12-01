"""Prescription edits: `updated_at` / `updated_by_id` on portal_prescriptions + `portal_prescription_revisions` table (idempotent)."""
from sqlalchemy import inspect, text

from app.models.portal import PortalPrescriptionRevision


def upgrade(engine):
    PortalPrescriptionRevision.__table__.create(bind=engine, checkfirst=True)
    cols = {c["name"] for c in inspect(engine).get_columns("portal_prescriptions")}
    ts = "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "DATETIME"
    with engine.begin() as conn:
        if "updated_at" not in cols:
            conn.execute(text(f"ALTER TABLE portal_prescriptions ADD COLUMN updated_at {ts}"))
        if "updated_by_id" not in cols:
            conn.execute(text("ALTER TABLE portal_prescriptions ADD COLUMN updated_by_id INTEGER"))
