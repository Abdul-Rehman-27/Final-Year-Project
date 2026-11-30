"""Reception portal (phase R1): check-in audit columns on appointments + `portal_checkin_scans` (idempotent)."""
from sqlalchemy import inspect, text

from app.db.session import Base


def _add(conn, insp, table, column, ddl):
    if column not in {c["name"] for c in insp.get_columns(table)}:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def upgrade(engine):
    Base.metadata.create_all(bind=engine)          # creates portal_checkin_scans on old databases
    insp = inspect(engine)
    with engine.begin() as conn:
        _add(conn, insp, "portal_appointments", "checked_in_by_id", "INTEGER")
        _add(conn, insp, "portal_appointments", "check_in_method", "VARCHAR(10)")
