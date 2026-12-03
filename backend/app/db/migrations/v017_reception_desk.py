"""Reception portal phase R2 (desk bookings): who booked a walk-in appointment + an index for day lists (idempotent).

Everything is inspected BEFORE the transaction starts: on PostgreSQL an inspector query inside the ALTER TABLE
transaction runs on a second connection and waits forever for the first one's table lock."""
from sqlalchemy import inspect, text


def upgrade(engine):
    insp = inspect(engine)
    has_column = "booked_by_id" in {c["name"] for c in insp.get_columns("portal_appointments")}
    has_index = "ix_portal_appointments_source" in {i["name"] for i in insp.get_indexes("portal_appointments")}
    if has_column and has_index:
        return
    with engine.begin() as conn:
        if not has_column:
            conn.execute(text("ALTER TABLE portal_appointments ADD COLUMN booked_by_id INTEGER"))
        if not has_index:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_portal_appointments_source ON portal_appointments (source)"))
