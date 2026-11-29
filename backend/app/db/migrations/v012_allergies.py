"""Allergies (Phase 4): allergy rows, the 'no known allergies' status and the append-only history (idempotent)."""
from app.db.session import Base


def upgrade(engine):
    import app.models  # noqa: F401  (registers the three allergy tables on Base.metadata)
    Base.metadata.create_all(bind=engine)
