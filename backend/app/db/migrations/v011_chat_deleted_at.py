"""Chat delete: `deleted_at` on chat_conversations (idempotent). A deleted chat is hidden and its messages erased, but the row stays for admin usage totals."""
from sqlalchemy import inspect, text


def upgrade(engine):
    insp = inspect(engine)
    if "chat_conversations" not in insp.get_table_names():
        return  # created fresh (with the column) by Base.metadata.create_all
    if "deleted_at" not in {c["name"] for c in insp.get_columns("chat_conversations")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE chat_conversations ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "ALTER TABLE chat_conversations ADD COLUMN deleted_at TIMESTAMP"))
