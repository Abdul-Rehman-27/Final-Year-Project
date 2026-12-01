"""Relevant-history evaluation cases: creates `evaluation_history_cases` (idempotent; touches no existing table)."""
from app.models.evaluation import HistoryBenchmarkCase


def upgrade(engine):
    HistoryBenchmarkCase.__table__.create(bind=engine, checkfirst=True)
